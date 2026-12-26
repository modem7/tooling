#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""link-rot: find dead and moved external (http/https) links in Markdown files.

Read-only on the files it scans. Standard library only. See README.md.
"""
import argparse
import fnmatch
import http
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import sys
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

VERSION = "0.1.1"
USER_AGENT = "link-rot/0.1 (+https://github.com/modem7/tooling)"
REDIRECTS = (301, 302, 303, 307, 308)
PERMANENT = (301, 308)
RETRY_STATUS = (429, 500, 502, 503, 504)
UNVERIFIABLE = (401, 403, 429)
DEAD_TTL = 3600.0  # seconds: failed results are re-checked after an hour at most
CACHE_VERSION = 1

# ---------------------------------------------------------------- extraction

FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
CODE_SPAN_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
URL_RE = re.compile(r"https?://[^\s<>\"'`\[\]]+", re.IGNORECASE)
PLACEHOLDER_RE = re.compile(r"[{}$\\|^]")
IGNORE_MARKER = "link-rot: ignore"


def clean_url(url):
    """Trim trailing punctuation and an unbalanced closing parenthesis."""
    while url:
        c = url[-1]
        if c in ".,;:!?*_~":
            url = url[:-1]
        elif c == ")" and url.count(")") > url.count("("):
            url = url[:-1]
        else:
            break
    return url


def extract(text, include_code=False):
    """Yield (line number, url) for every http(s) URL outside code."""
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        m = FENCE_RE.match(line)
        if m and not include_code:
            marker = m.group(1)
            if fence is None:
                fence = marker
                continue
            if marker[0] == fence[0] and len(marker) >= len(fence) and not m.group(2).strip():
                fence = None
                continue
        if fence is not None and not include_code:
            continue
        if IGNORE_MARKER in line:
            continue
        if not include_code:
            line = CODE_SPAN_RE.sub(lambda mo: " " * len(mo.group(0)), line)
        seen = set()
        for mo in URL_RE.finditer(line):
            url = clean_url(mo.group(0))
            if url not in seen and len(url) > 8:
                seen.add(url)
                yield number, url


# ------------------------------------------------------------------- ignores


def literal_ip(host):
    try:
        return ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return None


DEFAULT_IGNORE_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa",
                           ".test", ".invalid", ".example")
DEFAULT_IGNORE_HOSTS = ("localhost", "example.com", "example.net", "example.org")


class Ignore:
    def __init__(self, patterns, defaults, allow_addrs):
        self.url_globs, self.host_globs, self.nets = [], [], []
        self.defaults = defaults
        self.allow = allow_addrs
        for p in patterns:
            if "://" in p:
                self.url_globs.append(p)
                continue
            try:
                self.nets.append(ipaddress.ip_network(p, strict=False))
                continue
            except ValueError:
                pass
            self.host_globs.append(p.lower())

    def matches(self, url, host):
        for g in self.url_globs:
            if fnmatch.fnmatchcase(url, g):
                return True
        for g in self.host_globs:
            if fnmatch.fnmatchcase(host, g):
                return True
        ip = literal_ip(host)
        if ip is not None:
            if any(ip in n for n in self.nets if n.version == ip.version):
                return True
        if self.defaults:
            if host in DEFAULT_IGNORE_HOSTS or host.endswith(DEFAULT_IGNORE_SUFFIXES):
                return True
            if host.endswith((".example.com", ".example.net", ".example.org")):
                return True
            if ip is not None and not ip.is_global and str(ip) not in self.allow:
                return True
        return False


def read_patterns(path):
    out = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.split(" #")[0].strip()
            if line and not line.startswith("#"):
                out.append(line)
    return out


# ------------------------------------------------------------------- network


class Blocked(Exception):
    pass


class Limiter:
    """Minimum gap between request starts to one host."""

    def __init__(self, delay):
        self.delay = delay
        self.guard = threading.Lock()
        self.hosts = {}

    def wait(self, host):
        if self.delay <= 0:
            return
        with self.guard:
            slot = self.hosts.setdefault(host, [threading.Lock(), 0.0])
        with slot[0]:
            gap = slot[1] - time.monotonic()
            if gap > 0:
                time.sleep(gap)
            slot[1] = time.monotonic() + self.delay


def public_addrs(host, port, allow):
    """Resolve host; refuse if any address is not globally routable."""
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addrs = []
    for family, _, _, _, sockaddr in infos:
        ip = ipaddress.ip_address(sockaddr[0].split("%")[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global and str(ip) not in allow:
            raise Blocked(f"{host} is or resolves to non-public address {ip}")
        addrs.append((family, sockaddr))
    return addrs


class Checker:
    def __init__(self, opts):
        self.o = opts
        self.limiter = Limiter(opts.host_delay)
        self.allow = set(opts.test_allow_addr or [])
        self.tls = ssl.create_default_context()

    def request(self, method, parts):
        host = parts.hostname
        https = parts.scheme == "https"
        port = parts.port or (443 if https else 80)
        self.limiter.wait(host)
        addrs = public_addrs(host, port, self.allow)
        last = OSError("no address")
        sock = None
        for family, sockaddr in addrs:  # connect to the vetted address, never re-resolve
            s = socket.socket(family, socket.SOCK_STREAM)
            s.settimeout(self.o.timeout)
            try:
                s.connect(sockaddr)
                sock = s
                break
            except OSError as exc:
                s.close()
                last = exc
        if sock is None:
            raise last
        try:
            if https:
                sock = self.tls.wrap_socket(sock, server_hostname=host)
            ascii_host = host.encode("idna").decode("ascii")
            conn = http.client.HTTPConnection(ascii_host, port, timeout=self.o.timeout)
            # The Host header omits the port only if it is the scheme's default;
            # a plain HTTPConnection assumes 80 and would send "host:443".
            conn.default_port = 443 if https else 80
            conn.sock = sock
            target = urllib.parse.quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
            if parts.query:
                target += "?" + urllib.parse.quote(parts.query, safe="/%:@!$&'()*+,;=-._~?")
            conn.request(method, target, headers={
                "User-Agent": self.o.user_agent, "Accept": "*/*",
                "Accept-Encoding": "identity", "Connection": "close"})
            resp = conn.getresponse()
            result = (resp.status, resp.getheader("Location"), resp.getheader("Retry-After"))
            conn.close()
            return result
        finally:
            sock.close()

    def fetch(self, url):
        """HEAD, then GET when HEAD fails; retries. Returns (status, location)."""
        parts = urllib.parse.urlsplit(url)
        attempt = 0
        while True:
            error = None
            status = location = retry_after = None
            try:
                try:
                    status, location, retry_after = self.request("HEAD", parts)
                    if status >= 400:
                        status, location, retry_after = self.request("GET", parts)
                except (socket.timeout, TimeoutError, Blocked, socket.gaierror):
                    raise
                except (OSError, http.client.HTTPException):
                    status, location, retry_after = self.request("GET", parts)
            except Blocked:
                raise
            except (OSError, http.client.HTTPException, UnicodeError) as exc:
                error = exc
            if (error is not None or status in RETRY_STATUS) and attempt < self.o.retries:
                pause = self.o.retry_delay * (2 ** attempt)
                if retry_after and retry_after.strip().isdigit():
                    pause = max(pause, min(float(retry_after), 10.0))
                time.sleep(pause)
                attempt += 1
                continue
            if error is not None:
                raise NetError(describe(error))
            return status, location

    def probe(self, url):
        cur = url
        permanent = False
        for hop in range(self.o.max_redirects + 1):
            try:
                status, location = self.fetch(cur)
            except Blocked as exc:
                if hop == 0:
                    return {"kind": "blocked", "text": f"not checked: {exc}", "final": None}
                return {"kind": "error", "text": f"redirect refused: {exc}", "final": cur}
            except NetError as exc:
                text = str(exc) if hop == 0 else f"{exc} (after redirect to {cur})"
                return {"kind": "error", "text": text, "final": cur if hop else None}
            if status in REDIRECTS and location:
                nxt = urllib.parse.urldefrag(urllib.parse.urljoin(cur, location))[0]
                scheme = urllib.parse.urlsplit(nxt).scheme.lower()
                if scheme not in ("http", "https") or not urllib.parse.urlsplit(nxt).hostname:
                    return {"kind": "error", "text": f"redirect to unsupported target {nxt}", "final": None}
                permanent = permanent or status in PERMANENT
                cur = nxt
                continue
            return self.classify(url, cur, status, permanent)
        return {"kind": "error", "text": f"more than {self.o.max_redirects} redirects", "final": cur}

    @staticmethod
    def classify(url, final, status, permanent):
        phrase = reason(status)
        moved = final if final != url else None
        if 200 <= status < 300:
            if permanent:
                return {"kind": "redirect", "text": f"permanent redirect to {final}", "final": final}
            return {"kind": "ok", "text": str(status), "final": moved}
        if status in UNVERIFIABLE:
            return {"kind": "unverifiable", "text": f"{status} {phrase} (cannot verify)", "final": moved}
        suffix = f" (after redirect to {final})" if moved else ""
        return {"kind": "error", "text": f"{status} {phrase}{suffix}", "final": moved}


class NetError(Exception):
    pass


def reason(status):
    try:
        return http.HTTPStatus(status).phrase
    except ValueError:
        return "unexpected status"


def describe(exc):
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return "timeout"
    if isinstance(exc, socket.gaierror):
        return "DNS lookup failed"
    if isinstance(exc, ssl.SSLCertVerificationError):
        return f"TLS certificate error: {exc.verify_message}"
    if isinstance(exc, ssl.SSLError):
        return f"TLS error: {exc.reason or exc}"
    if isinstance(exc, ConnectionRefusedError):
        return "connection refused"
    if isinstance(exc, ConnectionResetError):
        return "connection reset"
    if isinstance(exc, http.client.HTTPException):
        return f"bad HTTP response ({type(exc).__name__})"
    return f"{type(exc).__name__}: {exc}"


# --------------------------------------------------------------------- cache


def load_cache(path, warn):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if data.get("version") == CACHE_VERSION and isinstance(data.get("entries"), dict):
            return data["entries"]
        warn(f"cache {path}: unknown format, ignored")
    except FileNotFoundError:
        pass
    except (OSError, ValueError, AttributeError) as exc:
        warn(f"cache {path}: unreadable ({exc}), ignored")
    return {}


def fresh(entry, now, ttl):
    try:
        age = now - float(entry["ts"])
        limit = ttl if entry["kind"] in ("ok", "redirect", "unverifiable") else min(ttl, DEAD_TTL)
        return 0 <= age < limit and "text" in entry
    except (KeyError, TypeError, ValueError):
        return False


def save_cache(path, entries, now, ttl, warn):
    keep = {u: e for u, e in entries.items() if fresh(e, now, ttl)}
    tmp = f"{path}.tmp.{os.getpid()}"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"version": CACHE_VERSION, "entries": keep}, fh, indent=0)
        os.replace(tmp, path)
    except OSError as exc:
        warn(f"cache {path}: not written ({exc.strerror or exc})")
        try:
            os.unlink(tmp)
        except OSError:
            pass


# --------------------------------------------------------------------- files


def find_markdown(paths, excludes):
    files = []
    for path in paths:
        if os.path.isfile(path):
            files.append(path)
            continue
        root = os.path.realpath(path)
        for dirpath, dirnames, filenames in os.walk(path):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d != "node_modules")
            for name in sorted(filenames):
                full = os.path.join(dirpath, name)
                if not name.lower().endswith(".md"):
                    continue
                if os.path.islink(full) and not os.path.realpath(full).startswith(root + os.sep):
                    continue
                files.append(full)
    out = []
    for f in files:
        rel = os.path.relpath(f)
        if not any(fnmatch.fnmatch(rel, g) for g in excludes):
            out.append(rel)
    return out


# ---------------------------------------------------------------------- main


def build_parser():
    p = argparse.ArgumentParser(
        prog="link-rot",
        description="Check external http(s) links in Markdown files. Exit 0 clean, 1 dead links, 2 usage error.")
    p.add_argument("paths", nargs="*", metavar="PATH", help="files or directories (default: current directory)")
    p.add_argument("--version", action="version", version=f"link-rot {VERSION}")
    p.add_argument("--json", action="store_true", help="print a JSON report instead of text")
    p.add_argument("--list", action="store_true", help="list the URLs found and whether they are ignored; no network")
    p.add_argument("--include-code", action="store_true", help="also scan fenced code blocks and code spans")
    p.add_argument("--exclude", action="append", default=[], metavar="GLOB", help="skip files matching GLOB (repeatable)")
    p.add_argument("--ignore-file", metavar="FILE", help="ignore patterns (default: .link-rot-ignore if present)")
    p.add_argument("--ignore", action="append", default=[], metavar="PATTERN", help="ignore pattern (repeatable)")
    p.add_argument("--no-default-ignore", action="store_true",
                   help="also check localhost, private addresses, example.com and reserved TLDs (the SSRF guard still applies)")
    p.add_argument("--timeout", type=float, default=10.0, help="seconds per connect/read (default 10)")
    p.add_argument("--retries", type=int, default=2, help="retries for network errors, 429 and 5xx (default 2)")
    p.add_argument("--retry-delay", type=float, default=1.0, help="first retry pause in seconds, doubles each time (default 1)")
    p.add_argument("--workers", type=int, default=8, help="hosts checked at once (default 8)")
    p.add_argument("--host-delay", type=float, default=1.0, help="minimum seconds between requests to one host (default 1)")
    p.add_argument("--max-redirects", type=int, default=10, help="redirects to follow (default 10)")
    p.add_argument("--fail-on-redirect", action="store_true", help="treat permanent (301/308) redirects as failures")
    p.add_argument("--fail-on-unverifiable", action="store_true", help="treat 401/403/429 as failures")
    p.add_argument("--cache", metavar="FILE", help="result cache file (default: none)")
    p.add_argument("--cache-ttl", type=float, default=24.0, metavar="HOURS",
                   help="how long a result is reused (default 24; failures at most 1)")
    p.add_argument("--user-agent", default=USER_AGENT, help="User-Agent header")
    p.add_argument("--test-allow-addr", action="append", metavar="ADDR", help=argparse.SUPPRESS)
    return p


def main(argv=None):
    o = build_parser().parse_args(argv)
    err = build_parser().error
    if o.timeout <= 0 or o.retries < 0 or o.workers < 1 or o.host_delay < 0 or o.retry_delay < 0 \
            or o.max_redirects < 0 or o.cache_ttl <= 0:
        err("a numeric option is out of range")

    def warn(msg):
        print(f"link-rot: warning: {msg}", file=sys.stderr)

    patterns = list(o.ignore)
    ignore_file = o.ignore_file
    if ignore_file is None and os.path.isfile(".link-rot-ignore"):
        ignore_file = ".link-rot-ignore"
    if ignore_file:
        try:
            patterns += read_patterns(ignore_file)
        except OSError as exc:
            err(f"cannot read ignore file {ignore_file}: {exc.strerror}")

    paths = o.paths or ["."]
    for p in paths:
        if not os.path.exists(p):
            err(f"no such file or directory: {p}")
    ignore = Ignore(patterns, not o.no_default_ignore, set(o.test_allow_addr or []))

    files = find_markdown(paths, o.exclude)
    found = []  # (file, line, url, host or None, ignored)
    for f in files:
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError as exc:
            warn(f"{f}: {exc.strerror}")
            continue
        for line, url in extract(text, o.include_code):
            try:
                sp = urllib.parse.urlsplit(url)
                host = (sp.hostname or "").lower()
                sp.port  # raises ValueError on a bad port
            except ValueError:
                host = ""
            skip = (not host or PLACEHOLDER_RE.search(url) is not None or ignore.matches(url, host))
            found.append((f, line, url, skip))

    if o.list:
        for f, line, url, skip in found:
            print(f"{f}:{line}: {url}: {'ignored' if skip else 'to check'}")
        return 0

    def nofrag(u):
        return urllib.parse.urldefrag(u)[0]

    todo = sorted({nofrag(u) for _, _, u, skip in found if not skip})
    now = time.time()
    ttl = o.cache_ttl * 3600.0
    cache = load_cache(o.cache, warn) if o.cache else {}
    results, from_cache, pending = {}, 0, []
    for u in todo:
        e = cache.get(u)
        if e and fresh(e, now, ttl):
            results[u] = {k: e.get(k) for k in ("kind", "text", "final")}
            from_cache += 1
        else:
            pending.append(u)

    checker = Checker(o)
    groups = {}
    for u in pending:
        groups.setdefault(urllib.parse.urlsplit(u).hostname.lower(), []).append(u)

    def run_host(urls):
        for u in urls:
            try:
                results[u] = checker.probe(u)
            except Exception as exc:  # one bad URL must not stop the run
                results[u] = {"kind": "error", "text": f"internal error: {type(exc).__name__}: {exc}", "final": None}

    with ThreadPoolExecutor(max_workers=o.workers) as pool:
        list(pool.map(run_host, groups.values()))

    if o.cache and pending:
        for u in pending:
            cache[u] = dict(results[u], ts=time.time())
        save_cache(o.cache, cache, time.time(), ttl, warn)

    findings = []
    counts = {"errors": 0, "warnings": 0}
    for f, line, url, skip in found:
        if skip:
            continue
        r = results[nofrag(url)]
        kind = r["kind"]
        if kind == "ok":
            continue
        level = "warning"
        if kind == "error" or (kind == "redirect" and o.fail_on_redirect) \
                or (kind == "unverifiable" and o.fail_on_unverifiable):
            level = "error"
        counts["errors" if level == "error" else "warnings"] += 1
        findings.append({"file": f, "line": line, "url": url, "level": level,
                         "kind": kind, "status": r["text"], "final": r["final"]})

    summary = {"files": len(files), "urls": len(found), "unique_checked": len(todo),
               "ignored": sum(1 for x in found if x[3]), "from_cache": from_cache, **counts}
    if o.json:
        print(json.dumps({"ok": counts["errors"] == 0, "summary": summary, "findings": findings}, indent=2))
    else:
        for x in findings:
            print(f"{x['file']}:{x['line']}: {x['url']}: {x['level']}: {x['status']}")
        print(f"link-rot: {summary['urls']} URLs in {summary['files']} files "
              f"({summary['unique_checked']} unique checked, {summary['from_cache']} from cache, "
              f"{summary['ignored']} ignored): {counts['errors']} errors, {counts['warnings']} warnings",
              file=sys.stderr)
    return 1 if counts["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
