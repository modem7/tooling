#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)

# Build checks for the image: usage pdfcheck/smoke-test.sh [image]
set -euo pipefail

image="${1:-tooling-pdfcheck:dev}"
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
chmod 0777 "$out"
run() { docker run --rm -v "$out:/work:ro" "$image" "$@"; }

# Fictional PDFs, written by the generator that ships in the image.
docker run --rm --entrypoint python3 -v "$out:/out" "$image" /opt/pdfcheck/fixtures.py /out

# A clean PDF passes, with and without page limits it meets.
run good.pdf >/dev/null || { echo "FAIL: good.pdf should pass" >&2; exit 1; }
run code-after-prose.pdf >/dev/null || { echo "FAIL: prose before a code block is not a heading" >&2; exit 1; }
run --max-pages 2 --min-pages 2 good.pdf >/dev/null || { echo "FAIL: good.pdf is 2 pages" >&2; exit 1; }

# Each bad PDF fails with exactly the check it was built for.
expect_fail() { # file check [options]
  local file="$1" check="$2" json status=0
  shift 2
  json="$(run --json "$@" "$file")" || status=$?
  [ "$status" -eq 1 ] || { echo "FAIL: $file should exit 1, got $status" >&2; exit 1; }
  if [ "$(printf '%s\n' "$json" | grep -c '"check":')" -ne 1 ] \
     || ! printf '%s\n' "$json" | grep -q "\"check\": \"$check\""; then
    echo "FAIL: $file should fail only the $check check" >&2
    printf '%s\n' "$json" >&2
    exit 1
  fi
}
expect_fail long.pdf max-pages --max-pages 2
expect_fail good.pdf min-pages --min-pages 3
expect_fail stranded-heading.pdf heading
expect_fail orphan.pdf orphan
expect_fail widow.pdf widow
expect_fail sparse.pdf empty

# Skipping a check turns it off; an unreadable file is exit 2, not a pass.
run --skip orphan orphan.pdf >/dev/null || { echo "FAIL: --skip orphan should pass orphan.pdf" >&2; exit 1; }
status=0
run missing.pdf >/dev/null 2>&1 || status=$?
[ "$status" -eq 2 ] || { echo "FAIL: a missing file should exit 2, got $status" >&2; exit 1; }

# The checker only reads: the mount is read-only and the bytes are unchanged.
before="$(cd "$out" && sha256sum -- *.pdf)"
run good.pdf orphan.pdf >/dev/null || true
[ "$before" = "$(cd "$out" && sha256sum -- *.pdf)" ] || { echo "FAIL: a PDF was modified" >&2; exit 1; }

# Not root.
[ "$(docker run --rm --entrypoint id "$image" -u)" != 0 ] || { echo "FAIL: runs as root" >&2; exit 1; }

echo "smoke test passed"
