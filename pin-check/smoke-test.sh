#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)

# Build checks for the image: usage pin-check/smoke-test.sh [image]
# Needs Docker and python3 on the host (for the fake GitHub API); no network, no token.
set -euo pipefail

image="${1:-tooling-pin-check:dev}"
here="$(cd "$(dirname "$0")" && pwd)"
tmp="$(mktemp -d)"
server=""
cleanup() { [ -z "$server" ] || kill "$server" 2>/dev/null || true; rm -rf "$tmp"; }
trap cleanup EXIT

run() { # dir args...
  local dir="$1"; shift
  docker run --rm -v "$dir:/work:ro" "$image" "$@"
}
fail() { echo "FAIL: $*" >&2; exit 1; }

expect_pass() { # dir args...
  local dir="$1"; shift
  run "$dir" "$@" >"$tmp/out" 2>&1 || { cat "$tmp/out" >&2; fail "expected a pass: $dir $*"; }
}
expect_fail() { # dir expected-text args...
  local dir="$1" want="$2"; shift 2
  local rc=0
  run "$dir" "$@" >"$tmp/out" 2>&1 || rc=$?
  [ "$rc" -eq 1 ] || { cat "$tmp/out" >&2; fail "expected exit 1, got $rc: $dir $*"; }
  grep -qF -- "$want" "$tmp/out" || { cat "$tmp/out" >&2; fail "expected '$want' in output: $dir $*"; }
}

ex="$here/examples"

# Clean tree passes, with and without JSON, and says the network check was skipped.
expect_pass "$ex/good" --offline
run "$ex/good" --offline --json >"$tmp/out" 2>/dev/null; grep -q '"ok": true' "$tmp/out" || fail "--json did not report ok"
run "$ex/good" >"$tmp/out" 2>&1 || fail "good tree failed without a token"
grep -qF "skipped tooling-images: GH_TOKEN is not set" "$tmp/out" || fail "missing skip message without a token"

# Each bad tree fails with a readable file:line message.
expect_fail "$ex/bad/unpinned-action" ".github/workflows/ci.yml:7: [actions] example-org/checkout-action@v4 is not pinned by a full commit SHA" --offline
expect_fail "$ex/bad/unpinned-action" ".github/workflows/ci.yml:8: [actions] example-org/setup-action@89abcdef0123 is pinned but has no version comment" --offline
expect_fail "$ex/bad/latest-image" "Dockerfile:1: [images] image python:latest uses the latest tag" --offline
expect_fail "$ex/bad/latest-image" "Dockerfile:2: [images] image registry.example.test/team/base has no tag" --offline
expect_fail "$ex/bad/latest-image" "compose.yml:3: [images] image registry.example.test/team/app has no tag" --offline
expect_fail "$ex/bad/latest-image" ".github/workflows/pdf.yml:4: [images] image registry.example.test/team/tool has no tag" --offline
expect_fail "$ex/bad/latest-image" ".github/workflows/pdf.yml:9: [images] image registry.example.test/team/tool:latest uses the latest tag" --offline
expect_pass "$ex/bad/digest" --offline                    # a digest is opt-in
expect_fail "$ex/bad/digest" "[images] image python:3.13-slim has no @sha256 digest" --offline --require-digest
expect_fail "$ex/bad/inconsistent" "requirements.txt:1: [consistency] widgetlib is pinned to 1.2.3 here but tool.py:2 has 1.3.0" --offline
expect_fail "$ex/bad/inconsistent" "tool.py:2: [consistency]" --offline
expect_fail "$ex/bad/unpinned-install" "Dockerfile:2: [installs] pip install of widgetlib has no == version" --offline
expect_fail "$ex/bad/unpinned-install" "Dockerfile:2: [installs] npm install of example-cli has no @version" --offline
expect_fail "$ex/bad/unpinned-install" "Dockerfile:5: [installs] npm install of other-cli@latest uses a moving @tag" --offline
expect_fail "$ex/bad/unpinned-install" ".github/workflows/ci.yml:9: [installs] pip install of another-lib" --offline
expect_fail "$ex/bad/unpinned-install" '"check": "installs"' --offline --json

# --check and --skip select checks.
expect_pass "$ex/bad/unpinned-install" --offline --check actions,images
expect_pass "$ex/bad/unpinned-install" --offline --skip installs
expect_pass "$ex/bad/unpinned-install" --offline --exclude 'Dockerfile' --exclude '*.yml'

# Ignore markers and the ignore file suppress findings.
expect_pass "$ex/bad/ignored" --offline
cp -r "$ex/bad/unpinned-action" "$tmp/ig" && printf '.github/workflows/*.yml actions\n' >"$tmp/ig/.pin-check-ignore"
expect_pass "$tmp/ig" --offline

# Usage errors exit 2.
for args in "--check nope" "--skip nope" "--bogus"; do
  rc=0; run "$ex/good" --offline $args >/dev/null 2>&1 || rc=$?
  [ "$rc" -eq 2 ] || fail "'$args' should exit 2, got $rc"
done
rc=0; run "$ex/good" /nonexistent --offline >/dev/null 2>&1 || rc=$?
[ "$rc" -eq 2 ] || fail "missing directory should exit 2, got $rc"

# The tooling-images check against a fake GitHub API on localhost (no real network, dummy token).
port="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')"
python3 -m http.server "$port" --bind 127.0.0.1 --directory "$ex/fake-api" >/dev/null 2>&1 &
server=$!
for _ in $(seq 1 50); do
  python3 -c "import socket,sys; socket.create_connection(('127.0.0.1',$port),0.2)" 2>/dev/null && break
  sleep 0.1
done
token="ghp_dummyTokenForSmokeTestOnly"
api() { # dir args...  (host network so the container reaches the fake server)
  local dir="$1"; shift
  docker run --rm --network host -e GH_TOKEN="$token" -v "$dir:/work:ro" "$image" --api-url "http://127.0.0.1:$port" "$@"
}
api "$ex/tooling-pin/ok" >"$tmp/out" 2>&1 || { cat "$tmp/out" >&2; fail "up-to-date tooling image should pass"; }
rc=0; api "$ex/tooling-pin/old" >"$tmp/out" 2>&1 || rc=$?
[ "$rc" -eq 1 ] && grep -qF "pdfs.yml:4: [tooling-images] tooling-md2pdf:0.1.1 is behind the newest release 0.2.0" "$tmp/out" \
  || { cat "$tmp/out" >&2; fail "outdated tooling image not reported (rc=$rc)"; }
rc=0; api "$ex/tooling-pin/missing" >"$tmp/out" 2>&1 || rc=$?
[ "$rc" -eq 1 ] && grep -qF "is not a released version (newest is 0.2.0)" "$tmp/out" \
  || { cat "$tmp/out" >&2; fail "unreleased tooling image not reported (rc=$rc)"; }
# --offline wins over a token: the old pin is not reported and the API is not called.
rc=0; docker run --rm --network host -e GH_TOKEN="$token" -v "$ex/tooling-pin/old:/work:ro" "$image" --offline --api-url "http://127.0.0.1:1" >"$tmp/out" 2>&1 || rc=$?
[ "$rc" -eq 0 ] || { cat "$tmp/out" >&2; fail "--offline should not use the network"; }
# An unreachable API is an error (exit 2), not a silent pass.
rc=0; docker run --rm --network host -e GH_TOKEN="$token" -v "$ex/tooling-pin/old:/work:ro" "$image" --api-url "http://127.0.0.1:1" >"$tmp/out" 2>&1 || rc=$?
[ "$rc" -eq 2 ] && grep -qF "lookup of modem7/tooling tags failed" "$tmp/out" || { cat "$tmp/out" >&2; fail "failed lookup should exit 2 (rc=$rc)"; }
# The token is never printed.
for f in "$tmp/out"; do ! grep -qF "$token" "$f" || fail "token appeared in output"; done
rc=0; api "$ex/tooling-pin/old" --json >"$tmp/out" 2>&1 || rc=$?
! grep -qF "$token" "$tmp/out" || fail "token appeared in JSON output"

# The mount stays read-only and untouched: the container user cannot write to it.
rc=0; docker run --rm -v "$ex/good:/work:ro" --entrypoint sh "$image" -c 'touch /work/x' >/dev/null 2>&1 || rc=$?
[ "$rc" -ne 0 ] || fail "mount was writable"

echo "smoke test passed"
