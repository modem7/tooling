#!/usr/bin/env bash
# Build checks for the image: usage scripts/smoke-test.sh [image]
set -euo pipefail

image="${1:-tooling:dev}"
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
chmod 0777 "$out"
here="$(cd "$(dirname "$0")/.." && pwd)"
run() { docker run --rm -v "$here/examples:/work:ro" -v "$out:/out" "$image" "$@"; }

run --theme cv --max-pages 2 cv.md -o /out
run --page-numbers report.md -o /out

for f in cv report; do
  [ "$(head -c 4 "$out/$f.pdf")" = "%PDF" ] || { echo "FAIL: $f.pdf is not a PDF" >&2; exit 1; }
done

if run --max-pages 0 cv.md -o /out/limit 2>/dev/null; then
  echo "FAIL: --max-pages 0 should have failed" >&2
  exit 1
fi
[ ! -e "$out/limit/cv.pdf" ] || { echo "FAIL: over-limit PDF was kept" >&2; exit 1; }

echo "smoke test passed"
