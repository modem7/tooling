#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)

# Run inside the image with no capabilities and no network: every recon tool is on
# PATH and answers its version flag, and the offline behaviour works. Only
# loopback is scanned.
set -euo pipefail

fail() { echo "FAIL: $*" >&2; exit 1; }

check() {
  local tool="$1" out
  shift
  command -v "$tool" >/dev/null || fail "missing tool: $tool"
  out="$("$tool" "$@" 2>&1)" || fail "$tool $* exited $?: $out"
  echo "ok $tool: $(grep -m1 -E '[0-9]+\.[0-9]+' <<<"$out" || true)"
}

check nmap --version
check nikto -Version
check whatweb --version
check sslscan --version
check ffuf -V
check wafw00f --version
check dig -v
check host -V
check whois --version
check sqlmap --version
check nuclei -version

# A connect scan works although root has no raw-socket capability.
python3 -m http.server 8765 --bind 127.0.0.1 >/dev/null 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
for _ in $(seq 50); do
  curl -fs -o /dev/null http://127.0.0.1:8765/ && break
  sleep 0.1
done
# whatweb and nikto load their plugins and reach a server.
out="$(whatweb --color=never http://127.0.0.1:8765/ 2>&1)" || fail "whatweb scan failed: $out"
grep -q 'SimpleHTTP' <<<"$out" || fail "whatweb did not identify the server: $out"
out="$(nikto -host http://127.0.0.1:8765/ -Tuning b -maxtime 60s -nointeractive 2>&1)" || true
grep -q 'SimpleHTTP' <<<"$out" || fail "nikto did not identify the server: $out"

out="$(nmap -p 8765 127.0.0.1)" || fail "nmap scan failed: $out"
grep -Eq '^8765/tcp +open' <<<"$out" || fail "nmap did not find the open port: $out"

# The baked templates are found without a download, and the default exclusions
# apply without any flag: no dos template is ever listed.
list="$(nuclei -silent -tl 2>&1)" || fail "nuclei could not list templates: $list"
grep -qi 'could not read nuclei-ignore' <<<"$list" && fail "nuclei did not read .nuclei-ignore"
count="$(grep -c '\.yaml$' <<<"$list")" || fail "nuclei listed no templates"
[ "$count" -gt 1000 ] || fail "only $count nuclei templates"
dos="$(nuclei -silent -tl -tags dos 2>/dev/null | grep -c '\.yaml$' || true)"
[ "$dos" = "0" ] || fail "$dos dos templates are not excluded"
echo "ok whatweb and nikto loopback scans, nmap connect scan, $count nuclei templates"
