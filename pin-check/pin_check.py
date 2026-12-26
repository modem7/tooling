#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""pin-check: report version pins that are outdated, unpinned or inconsistent.

Read-only on the tree it scans. Standard library only. Findings print as
`file:line: [check] message`; exit 0 clean, 1 findings, 2 usage or lookup error.
"""
import argparse
import fnmatch
import json
import os
import re
import shlex
import sys
import urllib.error
import urllib.request

CHECKS = ("actions", "images", "tooling-images", "consistency", "installs")
MAX_BYTES = 1_000_000
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".tox", "vendor"}
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
IGNORE_RE = re.compile(r"pin-check:\s*ignore(?:=([\w,-]+))?")


# ---------------------------------------------------------------- file walking

def kind_of(rel):
    """Return a coarse kind for a scannable file, or None to skip it."""
    base = os.path.basename(rel)
    low = base.lower()
    if low == "dockerfile" or low.startswith("dockerfile.") or low.endswith(".dockerfile"):
        return "docker"
    if low.endswith((".yml", ".yaml")):
        return "yaml"
    if low.endswith((".sh", ".bash")):
        return "shell"
    if low.endswith(".py"):
        return "python"
    if low.endswith(".toml") or (low.endswith(".txt") and "requirements" in low) or low == "makefile":
        return "text"
    return None


def walk(root, excludes):
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS
                         and not os.path.islink(os.path.join(dirpath, d)))
        for name in sorted(files):
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            if os.path.islink(path) or kind_of(rel) is None:
                continue
            if any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(name, g) for g in excludes):
                continue
            try:
                if os.path.getsize(path) > MAX_BYTES:
                    continue
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
            except (OSError, UnicodeDecodeError):
                continue
            yield rel, kind_of(rel), text.splitlines()


def logical_lines(lines):
    """Join backslash continuations: yield (first line number, text, [line numbers])."""
    i = 0
    while i < len(lines):
        start, parts, nums = i + 1, [], []
        while i < len(lines):
            raw = lines[i]
            nums.append(i + 1)
            if raw.rstrip().endswith("\\"):
                parts.append(raw.rstrip()[:-1])
                i += 1
                continue
            parts.append(raw)
            i += 1
            break
        yield start, " ".join(p.strip() for p in parts), nums


# --------------------------------------------------------------------- ignores

class Ignores:
    def __init__(self, path):
        self.rules = []  # (glob, set of checks or None)
        if path and os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                for raw in fh:
                    line = raw.split("#", 1)[0].strip()
                    if not line:
                        continue
                    parts = line.split()
                    checks = set(parts[1].split(",")) if len(parts) > 1 else None
                    self.rules.append((parts[0], checks))

    def file_ignored(self, rel, check):
        return any((fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(os.path.basename(rel), g))
                   and (c is None or check in c) for g, c in self.rules)

    @staticmethod
    def line_ignored(lines, nums, check):
        """Marker on any physical line of the statement, or on the line before it."""
        idx = [n - 1 for n in nums]
        if idx[0] > 0:
            idx.insert(0, idx[0] - 1)
        for i in idx:
            m = IGNORE_RE.search(lines[i])
            if m and (m.group(1) is None or check in m.group(1).split(",")):
                return True
        return False


# -------------------------------------------------------------------- findings

class Report:
    def __init__(self, enabled, ignores):
        self.enabled, self.ignores = enabled, ignores
        self.findings, self.skipped = [], []

    def add(self, rel, lines, nums, check, message):
        if self.ignores.file_ignored(rel, check) or self.ignores.line_ignored(lines, nums, check):
            return
        self.findings.append({"file": rel, "line": nums[0], "check": check, "message": message})


# ----------------------------------------------------------------- image rules

IMAGE_RE = r"(?:[A-Za-z0-9][\w.-]*(?::\d+)?/)?[\w.-]+(?:/[\w.-]+)*(?::[\w.${}-]+)?(?:@sha256:[0-9a-f]{64})?"
ENV_IMAGE_RE = re.compile(
    r"^\s*([A-Z][A-Z0-9_]*):\s*[\"']?((?:ghcr\.io|docker\.io|quay\.io|[\w-]+(?:\.[\w-]+)+(?::\d+)?)/[\w./-]+"
    r"(?::[\w.-]+)?(?:@sha256:[0-9a-f]{64})?)[\"']?\s*(?:#.*)?$")
DOCKER_VALUE_OPTS = {"-v", "--volume", "-e", "--env", "-p", "--publish", "-w", "--workdir", "-u", "--user",
                     "--name", "--entrypoint", "--network", "--net", "--platform", "--mount", "-l",
                     "--label", "--env-file", "--cap-add", "--cap-drop", "--add-host", "-h", "--hostname"}


def judge_image(ref, require_digest):
    """Return a problem string for an image reference, or None."""
    if not ref or ref.startswith("$") or "${{" in ref:
        return None
    name, _, digest = ref.partition("@")
    last = name.rsplit("/", 1)[-1]
    tag = last.split(":", 1)[1] if ":" in last else None
    if tag is None and not digest:
        return f"image {ref} has no tag (defaults to latest)"
    if tag == "latest":
        return f"image {ref} uses the latest tag"
    if require_digest and not digest:
        return f"image {ref} has no @sha256 digest"
    return None


def check_images(rel, kind, lines, rep, require_digest):
    stages = set()
    for start, text, nums in logical_lines(lines):
        stripped = text.strip()
        if stripped.startswith("#"):
            continue
        ref = None
        if kind == "docker":
            m = re.match(r"(?i)FROM\s+(?:--\S+\s+)*(\S+)(?:\s+AS\s+(\S+))?", stripped)
            if m:
                ref = m.group(1)
                if m.group(2):
                    stages.add(m.group(2).lower())
                if ref.lower() == "scratch" or ref.lower() in stages:
                    ref = None
        if kind == "yaml":
            m = re.match(r"(?:-\s+)?image:\s*[\"']?(" + IMAGE_RE + r")[\"']?\s*(?:#.*)?$", stripped)
            if m:
                ref = m.group(1)
            else:
                m = ENV_IMAGE_RE.match(text)
                if m:
                    ref = m.group(2)
        if kind in ("yaml", "shell", "docker", "text") and ref is None:
            ref = docker_run_image(stripped)
        problem = judge_image(ref, require_digest) if ref else None
        if problem:
            rep.add(rel, lines, nums, "images", problem)


def docker_run_image(text):
    m = re.search(r"\bdocker\s+(?:container\s+)?run\b(.*)", text)
    if not m:
        return None
    try:
        toks = shlex.split(re.split(r"\s(?:&&|\|\||;|\|)\s", m.group(1))[0], comments=False)
    except ValueError:
        return None
    i = 0
    while i < len(toks):
        t = toks[i]
        if t in DOCKER_VALUE_OPTS:
            i += 2
            continue
        if t.startswith("-"):
            i += 1
            continue
        return t
    return None


# ------------------------------------------------------------- GitHub Actions

def check_actions(rel, lines, rep):
    if not (rel.startswith(".github/") and rel.endswith((".yml", ".yaml"))):
        return
    for start, text, nums in logical_lines(lines):
        m = re.match(r"\s*(?:-\s+)?uses:\s*[\"']?([^\s\"'#]+)[\"']?\s*(#.*)?$", text)
        if not m:
            continue
        ref, comment = m.group(1), m.group(2) or ""
        if ref.startswith(("./", "docker://")) or "@" not in ref:
            continue
        action, _, version = ref.rpartition("@")
        if not SHA_RE.match(version):
            rep.add(rel, lines, nums, "actions",
                    f"{action}@{version} is not pinned by a full commit SHA")
        elif not re.search(r"#\s*v?\d", comment):
            rep.add(rel, lines, nums, "actions",
                    f"{action}@{version[:12]} is pinned but has no version comment (# vX.Y.Z)")


# ------------------------------------------------------------ pinned packages

PIP_PIN = re.compile(r"(?<![\w.-])([A-Za-z][A-Za-z0-9._-]*)(?:\[[^\]]*\])?==([0-9][\w.+!*-]*)")
NPM_PIN = re.compile(r"(?<![\w./-])((?:@[\w.-]+/)?[A-Za-z][\w.-]*)@(\d[\w.+-]*)")
NPM_WORDS = re.compile(r"\b(npm|npx|pnpm|yarn|bun)\b")


def norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def collect_pins(rel, kind, lines, pins, rep):
    for start, text, nums in logical_lines(lines):
        stripped = text.strip()
        if kind == "python" and not stripped.startswith("#"):
            continue  # only PEP 723 dependency comments, not code
        if kind != "python" and stripped.startswith("#"):
            continue
        body = stripped.split(" #", 1)[0] if kind != "python" else stripped
        found = [("pip", m.group(1), m.group(2)) for m in PIP_PIN.finditer(body)]
        if NPM_WORDS.search(body):
            found += [("npm", m.group(1), m.group(2)) for m in NPM_PIN.finditer(body)]
        for eco, name, ver in found:
            pins.setdefault((eco, norm(name)), []).append((rel, start, ver, lines, nums, name))


def check_consistency(pins, rep):
    for (eco, name), uses in sorted(pins.items()):
        versions = {u[2] for u in uses}
        if len(versions) < 2:
            continue
        for rel, line, ver, lines, nums, shown in uses:
            others = sorted({f"{r}:{l} has {v}" for r, l, v, *_ in uses if v != ver})
            rep.add(rel, lines, nums, "consistency",
                    f"{shown} is pinned to {ver} here but {'; '.join(others)}")


# ---------------------------------------------------------------- installers

PIP_VALUE_OPTS = {"-r", "--requirement", "-c", "--constraint", "-e", "--editable", "-i", "--index-url",
                  "--extra-index-url", "-t", "--target", "--prefix", "-f", "--find-links", "--python",
                  "--root", "--platform", "--python-version", "--implementation", "--abi", "--src",
                  "--cache-dir", "--progress-bar", "--timeout", "--retries", "--proxy", "--cert"}
SEGMENT_SPLIT = re.compile(r"\s*(?:&&|\|\||;|\|)\s*")
PIP_CMD = re.compile(r"^(?:\S*/)?(?:python[\d.]*\s+-m\s+)?(?:uv\s+)?pip[\d.]*\s+install\s+(.*)$|^uv\s+tool\s+install\s+(.*)$")
NPM_CMD = re.compile(r"^(?:\S*/)?(npm|pnpm|yarn|bun)\s+(install|i|add)\s*(.*)$")


def spec_problem(tok, ecosystem):
    """Return None if tok is fine, else a short reason. Paths, URLs and variables are left alone."""
    if tok.startswith(("$", ".", "/", "~")) or "://" in tok or tok.endswith((".whl", ".tar.gz", ".zip", ".txt")):
        return None
    if ecosystem == "pip":
        if "==" in tok or "===" in tok or " @ " in tok or "@" in tok:
            return None
        return "has no == version"
    if tok.startswith("@") and tok.count("@") == 1:
        return "has no @version"
    if "@" not in tok:
        return "has no @version"
    if tok.rsplit("@", 1)[1] in ("latest", "next", ""):
        return "uses a moving @tag"
    return None


def check_installs(rel, kind, lines, rep):
    if kind not in ("docker", "yaml", "shell", "text"):
        return
    for start, text, nums in logical_lines(lines):
        stripped = text.strip()
        if stripped.startswith("#"):
            continue
        if kind == "docker":
            m = re.match(r"(?i)RUN\s+(.*)", stripped)
            if not m:
                continue
            stripped = m.group(1)
        else:
            stripped = re.sub(r"^(?:-\s+)?(?:run|command|script):\s*[|>]?[-+]?\s*", "", stripped)
        for seg in SEGMENT_SPLIT.split(stripped.split(" #", 1)[0]):
            seg = seg.strip().strip("\"'")
            try:
                m = PIP_CMD.match(seg)
                if m:
                    args = shlex.split(m.group(1) or m.group(2) or "")
                    eco = "pip"
                else:
                    m = NPM_CMD.match(seg)
                    if not m:
                        continue
                    args, eco = shlex.split(m.group(3)), "npm"
            except ValueError:
                continue
            i, specs = 0, []
            while i < len(args):
                a = args[i]
                if eco == "pip" and a in PIP_VALUE_OPTS:
                    if a in ("-r", "--requirement", "-e", "--editable", "-c", "--constraint"):
                        specs = None  # installs from a file or a path: out of scope
                        break
                    i += 2
                    continue
                if a.startswith("-"):
                    i += 1
                    continue
                specs.append(a)
                i += 1
            for spec in specs or []:
                why = spec_problem(spec, eco)
                if why:
                    rep.add(rel, lines, nums, "installs", f"{eco} install of {spec} {why}")


# ------------------------------------------------------- tooling image lookup

TOOLING_REF = re.compile(r"ghcr\.io/modem7/tooling-([a-z0-9-]+):(v?\d+(?:\.\d+)*)(?![\w.-])")
TAG_RE = re.compile(r"^([a-z0-9-]+)-v(\d+(?:\.\d+)*)$")


def vkey(v):
    return tuple(int(x) for x in v.lstrip("v").split("."))


def fetch_tags(api_url, repo, token):
    tags, page = [], 1
    while True:
        url = f"{api_url.rstrip('/')}/repos/{repo}/tags?per_page=100&page={page}"
        req = urllib.request.Request(url, headers={
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
            "User-Agent": "pin-check"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            batch = json.load(resp)
        tags += [t["name"] for t in batch if isinstance(t, dict) and "name" in t]
        if len(batch) < 100 or page >= 10:
            return tags
        page += 1


def latest_by_tool(tags):
    out = {}
    for t in tags:
        m = TAG_RE.match(t)
        if m:
            out.setdefault(m.group(1), set()).add(m.group(2))
    return out


def check_tooling_refs(rel, lines, rep, latest):
    for start, text, nums in logical_lines(lines):
        for m in TOOLING_REF.finditer(text):
            tool, ver = m.group(1), m.group(2).lstrip("v")
            known = latest.get(tool)
            if not known:
                rep.add(rel, lines, nums, "tooling-images", f"tooling-{tool} has no release tags to compare with")
                continue
            newest = max(known, key=vkey)
            if ver not in known:
                rep.add(rel, lines, nums, "tooling-images",
                        f"tooling-{tool}:{ver} is not a released version (newest is {newest})")
            elif vkey(ver) < vkey(newest):
                rep.add(rel, lines, nums, "tooling-images",
                        f"tooling-{tool}:{ver} is behind the newest release {newest}")


# ------------------------------------------------------------------------ main

def parse_checks(value):
    names = [n.strip() for n in value.split(",") if n.strip()]
    bad = [n for n in names if n not in CHECKS]
    if bad:
        raise ValueError(f"unknown check: {', '.join(bad)} (known: {', '.join(CHECKS)})")
    return names


def main(argv=None):
    p = argparse.ArgumentParser(prog="pin-check", description="Report outdated, unpinned or inconsistent version pins.")
    p.add_argument("root", nargs="?", default=".", help="directory to scan (default: current directory)")
    p.add_argument("--check", default=",".join(CHECKS), help="comma-separated checks to run (default: all)")
    p.add_argument("--skip", default="", help="comma-separated checks to leave out")
    p.add_argument("--offline", action="store_true", help="never use the network (skips tooling-images)")
    p.add_argument("--json", action="store_true", help="print JSON instead of text")
    p.add_argument("--exclude", action="append", default=[], metavar="GLOB", help="skip matching files (repeatable)")
    p.add_argument("--ignore-file", default=None, help="ignore file (default: <root>/.pin-check-ignore)")
    p.add_argument("--require-digest", action="store_true", help="images must carry an @sha256 digest")
    p.add_argument("--tooling-repo", default="modem7/tooling", help="repo whose <tool>-v<version> tags are the releases")
    p.add_argument("--api-url", default="https://api.github.com", help="GitHub API base URL (for tests)")
    try:
        args = p.parse_args(argv)
        enabled = [c for c in parse_checks(args.check) if c not in parse_checks(args.skip)]
    except ValueError as e:
        print(f"pin-check: {e}", file=sys.stderr)
        return 2
    except SystemExit as e:
        return 2 if e.code else 0
    if not os.path.isdir(args.root):
        print(f"pin-check: not a directory: {args.root}", file=sys.stderr)
        return 2

    ignores = Ignores(args.ignore_file or os.path.join(args.root, ".pin-check-ignore"))
    rep = Report(enabled, ignores)
    error = None

    latest = None
    if "tooling-images" in enabled:
        token = os.environ.get("GH_TOKEN", "")
        if args.offline:
            rep.skipped.append({"check": "tooling-images", "reason": "--offline"})
        elif not token:
            rep.skipped.append({"check": "tooling-images", "reason": "GH_TOKEN is not set"})
        else:
            try:
                latest = latest_by_tool(fetch_tags(args.api_url, args.tooling_repo, token))
            except (urllib.error.URLError, OSError, ValueError) as e:
                # Never echo the exception text beyond its type: URLs and headers stay out.
                error = f"tooling-images: lookup of {args.tooling_repo} tags failed ({type(e).__name__})"

    pins = {}
    for rel, kind, lines in walk(args.root, args.exclude):
        if "actions" in enabled and kind == "yaml":
            check_actions(rel, lines, rep)
        if "images" in enabled:
            check_images(rel, kind, lines, rep, args.require_digest)
        if "consistency" in enabled:
            collect_pins(rel, kind, lines, pins, rep)
        if "installs" in enabled:
            check_installs(rel, kind, lines, rep)
        if latest is not None:
            check_tooling_refs(rel, lines, rep, latest)
    if "consistency" in enabled:
        check_consistency(pins, rep)

    rep.findings.sort(key=lambda f: (f["file"], f["line"], f["check"], f["message"]))
    if args.json:
        print(json.dumps({"ok": not rep.findings and not error, "findings": rep.findings,
                          "skipped": rep.skipped, "error": error}, indent=2))
    else:
        for f in rep.findings:
            print(f"{f['file']}:{f['line']}: [{f['check']}] {f['message']}")
        for s in rep.skipped:
            print(f"pin-check: skipped {s['check']}: {s['reason']}", file=sys.stderr)
        if rep.findings:
            print(f"{len(rep.findings)} finding(s)", file=sys.stderr)
    if error:
        print(f"pin-check: {error}", file=sys.stderr)
    if rep.findings:
        return 1
    return 2 if error else 0


if __name__ == "__main__":
    sys.exit(main())
