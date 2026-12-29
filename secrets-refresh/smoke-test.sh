#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)

# Build checks for the image: usage secrets-refresh/smoke-test.sh [image]
# Needs Docker. Uses a throwaway age key, invented values and a fake Infisical; no token.
set -euo pipefail

image="${1:-tooling-secrets-refresh:dev}"
here="$(cd "$(dirname "$0")" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

# A throwaway key. The container runs as uid 1000, so it must be able to read it.
docker run --rm alpine:3.22 sh -c 'apk add -q --no-cache age && age-keygen 2>/dev/null' >"$tmp/key.txt"
recipient="$(sed -n 's/^# public key: //p' "$tmp/key.txt")"
[ -n "$recipient" ] || fail "no age key was made"
chmod 755 "$tmp" && chmod 644 "$tmp/key.txt"

# Both sides: in lockstep passes, every kind of difference fails (see the tests).
docker run --rm \
  -v "$here/tests:/opt/secrets-refresh/tests:ro" -v "$tmp/key.txt:/key.txt:ro" \
  -e SOPS_AGE_KEY_FILE=/key.txt -e TEST_AGE_RECIPIENT="$recipient" \
  --entrypoint python3 "$image" -m unittest discover -s /opt/secrets-refresh/tests

expect_exit_2() { # args...
  local rc=0
  docker run --rm -e INFISICAL_UNIVERSAL_AUTH_CLIENT_ID=demo -e INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET=demo \
    "$image" "$@" >"$tmp/out" 2>&1 || rc=$?
  [ "$rc" -eq 2 ] || { cat "$tmp/out" >&2; fail "expected exit 2, got $rc: $*"; }
}
expect_exit_2
expect_exit_2 check /work/none.sops.env --url http://127.0.0.1:1 --project-id demo

echo "smoke test passed"
