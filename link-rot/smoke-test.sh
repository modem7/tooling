#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)

# Build checks for the image: usage link-rot/smoke-test.sh [image]
# Needs no external network: a fictional HTTP server runs in a container and
# the checks share its loopback. 127.0.0.1 is exempted from the SSRF guard with
# the test-only --test-allow-addr option; the private addresses it redirects to
# are not, so they prove the guard.
set -euo pipefail

image="${1:-tooling-link-rot:dev}"
here="$(cd "$(dirname "$0")" && pwd)"
tmp="$(mktemp -d)"
srv="link-rot-smoke-$$"
cleanup() { docker rm -f "$srv" >/dev/null 2>&1 || true; rm -rf "$tmp"; }
trap cleanup EXIT

fail() { echo "FAIL: $*" >&2; exit 1; }

docker run -d --name "$srv" -v "$here/tests:/t:ro" --entrypoint python3 "$image" /t/server.py >/dev/null
for _ in $(seq 1 50); do
  docker exec "$srv" python3 -c "import urllib.request as r; r.urlopen('http://127.0.0.1:8080/ok')" \
    >/dev/null 2>&1 && break
  sleep 0.2
done
docker exec "$srv" python3 -c "import urllib.request as r; r.urlopen('http://127.0.0.1:8080/ok')" \
  >/dev/null 2>&1 || fail "test server did not start"

# lr DIR args...: run against a read-only mount, sharing the server's loopback.
# A file argument mounts its folder and is passed as the PATH.
lr() {
  local dir="$1" file=(); shift
  if [ -f "$dir" ]; then file=("$(basename "$dir")"); dir="$(dirname "$dir")"; fi
  docker run --rm --network "container:$srv" -v "$dir:/work:ro" "$image" \
    --test-allow-addr 127.0.0.1 --host-delay 0 --retry-delay 0.1 "$@" "${file[@]}"
}
# offline DIR args...: no network at all, no test allowance.
offline() {
  local dir="$1"; shift
  docker run --rm --network none -v "$dir:/work:ro" "$image" "$@"
}
run() { # dir -> sets rc, out (stdout+stderr)
  rc=0; "$@" >"$tmp/out" 2>&1 || rc=$?
  out="$(cat "$tmp/out")"
}
expect() { # rc text... after a run
  local want_rc="$1"; shift
  [ "$rc" -eq "$want_rc" ] || { echo "$out" >&2; fail "expected exit $want_rc, got $rc"; }
  local t
  for t in "$@"; do
    grep -qF -- "$t" <<<"$out" || { echo "$out" >&2; fail "expected '$t' in output"; }
  done
}
reject() { # text... must not be in the last output
  local t
  for t in "$@"; do
    ! grep -qF -- "$t" <<<"$out" || { echo "$out" >&2; fail "unexpected '$t' in output"; }
  done
}

B="http://127.0.0.1:8080"
T="$here/tests"

# --- extraction (no network) ---
docker run --rm --network none -v "$T/extract:/work:ro" "$image" --list >"$tmp/list"
diff -u - "$tmp/list" <<'LIST' || fail "extraction differs"
forms.md:3: https://a.example.net/one: ignored
forms.md:3: https://b.invalid/two: ignored
forms.md:3: https://c.invalid/three.png: ignored
forms.md:4: https://d.invalid/four: ignored
forms.md:4: https://e.invalid/five: ignored
forms.md:4: https://f.invalid/six: ignored
forms.md:4: https://g.invalid/seven: ignored
forms.md:5: https://h.invalid/wiki/Foo_(bar): ignored
forms.md:5: https://i.invalid/page#top: ignored
forms.md:8: https://j.invalid/ref: ignored
forms.md:9: https://k.invalid/html: ignored
forms.md:15: https://l.invalid/after: ignored
forms.md:16: https://m.invalid/{id}: ignored
LIST
docker run --rm --network none -v "$T/extract:/work:ro" "$image" --list --include-code >"$tmp/list"
grep -q "hidden.invalid/in-fence" "$tmp/list" || fail "--include-code did not scan fences"

# --- Host header: the port is sent only when it is not the scheme's default ---
docker run --rm -i --network none --entrypoint python3 "$image" - <<'PY' || fail "wrong Host header"
import io, sys, urllib.parse
sys.path.insert(0, "/opt/link-rot")
import link_rot as lr

sent = []

class Sock:
    def settimeout(self, t): pass
    def connect(self, addr): pass
    def close(self): pass
    def sendall(self, data): sent.append(data)
    def makefile(self, *a, **k): return io.BytesIO(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")

class Opts:
    host_delay = 0
    timeout = 1
    user_agent = "test"
    test_allow_addr = []

lr.socket.socket = lambda *a: Sock()
lr.public_addrs = lambda host, port, allow: [(2, (host, port))]
checker = lr.Checker(Opts())
checker.tls.wrap_socket = lambda sock, server_hostname: sock
for url, want in (("https://a.example/", "a.example"), ("http://a.example/", "a.example"),
                  ("https://a.example:8443/", "a.example:8443"), ("http://a.example:443/", "a.example:443")):
    sent.clear()
    checker.request("GET", urllib.parse.urlsplit(url))
    got = [l for l in b"".join(sent).split(b"\r\n") if l.startswith(b"Host:")]
    assert got == [b"Host: " + want.encode()], (url, got)
PY

# --- clean input passes: every URL form, HEAD fallback, retry, plain headers ---
run lr "$T/good"; expect 0 "0 errors, 0 warnings"; reject "error:" "warning:"
run lr "$T/good" --json; expect 0 '"ok": true'
# Default ignores need no network at all.
run offline "$T/good" --list; expect 0 "http://localhost:9/x: ignored" "https://example.com/nothing: ignored" \
  "http://10.1.2.3/: ignored" "http://host.test/: ignored" "http://nas.local/: ignored"

# --- each bad fixture fails (or warns) with a readable file:line message ---
run lr "$T/bad/dead.md"; expect 1 "dead.md:3: $B/missing: error: 404 Not Found" \
  "dead.md:4: $B/gone: error: 410 Gone" "dead.md:4: $B/boom: error: 500 Internal Server Error"
run lr "$T/bad/dead.md" --json; expect 1 '"ok": false' '"level": "error"'

run lr "$T/bad/moved.md"; expect 0 "$B/moved: warning: permanent redirect to $B/ok" \
  "$B/moved308: warning: permanent redirect to $B/ok"; reject "$B/temp"
run lr "$T/bad/moved.md" --fail-on-redirect; expect 1 "moved.md:3: $B/moved: error: permanent redirect"

run lr "$T/bad/unverifiable.md"; expect 0 "$B/forbidden: warning: 403 Forbidden (cannot verify)" \
  "$B/limited: warning: 429 Too Many Requests (cannot verify)"
run lr "$T/bad/unverifiable.md" --fail-on-unverifiable; expect 1 "error: 403 Forbidden"

run lr "$T/bad/redirect-dead.md"; expect 1 "$B/moved-to-missing: error: 404 Not Found (after redirect to $B/missing)" \
  "$B/loop: error: more than 10 redirects"

run lr "$T/bad/slow.md" --timeout 1 --retries 0; expect 1 "$B/slow: error: timeout"
run lr "$T/bad/slow.md" --timeout 6 --retries 0; expect 0 "0 errors"

# --- SSRF guard: redirects to private, link-local and loopback addresses are refused ---
run lr "$T/bad/ssrf.md"; expect 1 "$B/to-private: error: redirect refused: 10.0.0.1 is or resolves to non-public address 10.0.0.1" \
  "$B/to-metadata: error: redirect refused: 169.254.169.254" "$B/to-loopback6: error: redirect refused: ::1"
# Without the test allowance the loopback test server itself is off limits (and nothing connects).
mkdir "$tmp/one"; printf '[x](%s/ok)\n' "$B" >"$tmp/one/one.md"
run offline "$tmp/one" --no-default-ignore --retries 0; expect 0 "non-public address 127.0.0.1" "0 errors"; reject "error:"

# --- code blocks are skipped unless asked ---
run lr "$T/bad/code.md"; expect 0 "0 URLs" 
run lr "$T/bad/code.md" --include-code; expect 1 "code.md:2: $B/missing: error: 404"

# --- ignore patterns: option, file, per-URL glob ---
run lr "$T/bad/dead.md" --ignore "127.0.0.1"; expect 0 "0 errors"
run lr "$T/bad/dead.md" --ignore "$B/missing" --ignore "$B/gone" --ignore "$B/boom"; expect 0 "0 errors"
mkdir "$tmp/ign"; cp "$T/bad/dead.md" "$tmp/ign/"
printf '# comment\n%s/m*   # trailing note\n127.0.0.0/8\n' "$B" >"$tmp/ign/.link-rot-ignore"
run lr "$tmp/ign"; expect 0 "0 errors"
run lr "$tmp/ign" --ignore-file /nonexistent; expect 2 "cannot read ignore file"

# --- cache: the second run needs no network ---
mkdir -m 0777 "$tmp/cache"
mkdir "$tmp/mv"; cp "$T/bad/moved.md" "$tmp/mv/"
cached() { docker run --rm "${@:1:1}" -v "$tmp/mv:/work:ro" -v "$tmp/cache:/cache" "$image" \
  --test-allow-addr 127.0.0.1 --host-delay 0 --cache /cache/c.json "${@:2}"; }
rc=0; cached "--network=container:$srv" >"$tmp/out" 2>&1 || rc=$?; out="$(cat "$tmp/out")"
expect 0 "permanent redirect" "0 from cache"
[ -s "$tmp/cache/c.json" ] || fail "cache file not written"
rc=0; cached "--network=none" >"$tmp/out" 2>&1 || rc=$?; out="$(cat "$tmp/out")"
expect 0 "permanent redirect" "3 from cache" "$B/moved: warning"
# An unwritable cache location is a warning, never a failure.
run lr "$tmp/mv" --cache /work/c.json; expect 0 "warning: cache /work/c.json: not written"

# --- per-host rate limit: 3 URLs on one host, 1 s apart, take at least 2 s ---
printf '[a](%s/ok?1) [b](%s/ok?2) [c](%s/ok?3)\n' "$B" "$B" "$B" >"$tmp/ign/rate.md"
rm -f "$tmp/ign/.link-rot-ignore" "$tmp/ign/dead.md"
start=$(date +%s)
docker run --rm --network "container:$srv" -v "$tmp/ign:/work:ro" "$image" --test-allow-addr 127.0.0.1 --host-delay 1 >/dev/null 2>&1 \
  || fail "rate-limited run failed"
[ $(( $(date +%s) - start )) -ge 2 ] || fail "per-host delay not applied"

# --- usage errors exit 2 ---
run offline "$T/good" --timeout 0; expect 2 "out of range"
run offline "$T/good" --nope; expect 2
run offline "$T/good" /nonexistent; expect 2 "no such file"

# --- the mount is untouched: a writable copy is unchanged after a run ---
cp -r "$T/good" "$tmp/rw"; sum_before="$(cd "$tmp/rw" && find . -type f -exec sha256sum {} + | sort)"
docker run --rm --network "container:$srv" -v "$tmp/rw:/work" "$image" --test-allow-addr 127.0.0.1 --host-delay 0 >/dev/null 2>&1
[ "$sum_before" = "$(cd "$tmp/rw" && find . -type f -exec sha256sum {} + | sort)" ] || fail "link-rot changed the repository"
[ -z "$(ls -A "$tmp/rw" | grep -v '^index.md$' || true)" ] || fail "link-rot left files behind"

echo "smoke test passed"
