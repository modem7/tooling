# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Checks `ips` (public IPv4 addresses) and `macs` (MAC addresses)."""

import fnmatch
import ipaddress
import os
import re

from .core import Context, Finding, check, find_text_files

IGNORE_MARKERS = ("docs-lint: ignore", "ip-scan: ignore")  # second: cheat-sheets name
CONTEXT_MAX = 100

ALLOWED_NETS = [ipaddress.ip_network(n) for n in (
    "192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24",  # documentation
    "127.0.0.0/8", "0.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
    "100.64.0.0/10", "169.254.0.0/16", "224.0.0.0/4", "240.0.0.0/4", "198.18.0.0/15",
)]

PUBLIC_RESOLVERS = {ipaddress.ip_address(a) for a in (
    "1.1.1.1", "1.0.0.1", "9.9.9.9", "149.112.112.112",
    "8.8.8.8", "8.8.4.4", "208.67.222.222", "208.67.220.220",
)}

# Dotted quad not inside a longer dotted number or word (1.2.3.4.5, v3.2.0.2).
IP_RE = re.compile(r"(?<![\w.])(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})(?!\w|\.\d)")
# Six hex pairs joined by one separator kind, not part of a longer run.
MAC_RE = re.compile(
    r"(?<![0-9A-Fa-f:.-])"
    r"((?:[0-9A-Fa-f]{2}([:-]))(?:[0-9A-Fa-f]{2}\2){4}[0-9A-Fa-f]{2})"
    r"(?![0-9A-Fa-f]|[:-][0-9A-Fa-f])"
)
# Locally administered or reserved examples that carry no real vendor data.
MAC_OK = {"00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff"}
DOC_MAC_PREFIX = "00:00:5e:00:53:"  # RFC 7042 documentation range


def is_mask(addr):
    v = int(addr)
    inv = ~v & 0xFFFFFFFF
    return (inv & (inv + 1)) == 0 or (v & (v + 1)) == 0


def load_allowlist(path):
    """List of (network, glob or None). Raises ValueError on a bad line."""
    entries = []
    if not os.path.isfile(path):
        return entries
    with open(path, encoding="utf-8", errors="replace") as fh:
        for num, raw in enumerate(fh, 1):
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) > 2:
                raise ValueError("{}:{}: expected `IP [GLOB]`".format(path, num))
            try:
                net = ipaddress.IPv4Network(parts[0], strict=False)
            except ValueError:
                raise ValueError("{}:{}: bad IP or CIDR: {}".format(path, num, parts[0]))
            entries.append((net, parts[1] if len(parts) == 2 else None))
    return entries


def ip_allowed(addr, rel_path, allowlist):
    if addr in PUBLIC_RESOLVERS or is_mask(addr):
        return True
    if any(addr in net for net in ALLOWED_NETS):
        return True
    return any(addr in net and (g is None or fnmatch.fnmatchcase(rel_path, g))
               for net, g in allowlist)


def _snippet(line):
    text = line.strip()
    return text if len(text) <= CONTEXT_MAX else text[:CONTEXT_MAX - 3] + "..."


@check("ips", "real-looking public IPv4 addresses (allowlist: .ip-allowlist; --ip-all-files for non-Markdown)")
def check_ips(ctx: Context):
    allow_path = os.path.join(ctx.cwd, str(ctx.options.get("allowlist", ".ip-allowlist")))
    try:
        allowlist = load_allowlist(allow_path)
    except ValueError as exc:
        raise SystemExit("docs-lint: error: " + str(exc))
    allow_abs = os.path.abspath(allow_path)
    files = find_text_files(ctx) if ctx.options.get("ip_all_files") else ctx.files
    for path in files:
        if os.path.abspath(path) == allow_abs:
            continue
        name = ctx.rel(path)
        for num, line in enumerate(ctx.read(path).splitlines(), 1):
            if any(m in line for m in IGNORE_MARKERS):
                continue
            for m in IP_RE.finditer(line):
                try:
                    addr = ipaddress.IPv4Address(m.group(1))
                except ValueError:
                    continue
                if not ip_allowed(addr, name, allowlist):
                    yield Finding(name, num, "ips",
                                  "public IP {} ({})".format(m.group(1), _snippet(line)))


@check("macs", "MAC addresses (opt-in; use the documentation range 00:00:5e:00:53:xx)",
       default=False)
def check_macs(ctx: Context):
    for path in ctx.files:
        name = ctx.rel(path)
        for num, line in enumerate(ctx.read(path).splitlines(), 1):
            if any(m in line for m in IGNORE_MARKERS):
                continue
            for m in MAC_RE.finditer(line):
                norm = m.group(1).lower().replace("-", ":")
                if norm in MAC_OK or norm.startswith(DOC_MAC_PREFIX):
                    continue
                yield Finding(name, num, "macs",
                              "MAC address {} ({})".format(m.group(1), _snippet(line)))
