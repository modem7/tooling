#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)

# Build checks for the image: usage cv-lint/smoke-test.sh [image]
set -euo pipefail

image="${1:-tooling-cv-lint:dev}"
here="$(cd "$(dirname "$0")" && pwd)"
run() { docker run --rm -v "$here/examples:/work:ro" "$image" "$@"; }

# Clean fixtures pass, even under --strict.
run --strict clean-cv.md clean-letter.md clean-cv.yaml 2>/dev/null

# Each bad fixture fails under --strict, with the expected check named.
expect_fail() {
  local check="$1"; shift
  local out
  if out="$(run --strict "$@" 2>&1)"; then
    echo "FAIL: $* should have failed" >&2
    exit 1
  fi
  grep -q "\[$check\]" <<<"$out" || { echo "FAIL: $* did not report [$check]" >&2; echo "$out" >&2; exit 1; }
}
expect_fail dash bad-dash.md
expect_fail full-stops bad-fullstops.md
expect_fail untagged-bullet --select untagged-bullet bad-untagged.md
expect_fail untagged-bullet bad-cv.yaml
expect_fail empty-bullet bad-misc.md
expect_fail double-space bad-misc.md
expect_fail repeated-word bad-misc.md
expect_fail trailing-whitespace bad-misc.md
expect_fail placeholder bad-misc.md

# Warnings alone exit 0 without --strict; errors always exit 1.
run bad-dash.md bad-fullstops.md >/dev/null 2>&1 || { echo "FAIL: warnings should exit 0" >&2; exit 1; }
if run bad-misc.md >/dev/null 2>&1; then echo "FAIL: errors should exit 1" >&2; exit 1; fi

# --ignore skips a check; --json is valid JSON.
run --strict --ignore dash bad-dash.md >/dev/null 2>&1 || { echo "FAIL: --ignore dash" >&2; exit 1; }
run --json bad-dash.md 2>/dev/null | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d["warnings"]==2 and d["ok"]' \
  || { echo "FAIL: --json output" >&2; exit 1; }

# A missing file is a usage error (2), and the mount is read-only.
rc=0; run nope.md >/dev/null 2>&1 || rc=$?
[ "$rc" = 2 ] || { echo "FAIL: missing file should exit 2, got $rc" >&2; exit 1; }

echo "smoke test passed"
