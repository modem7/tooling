#!/usr/bin/env bash
# Build checks for the image: usage md2pdf/smoke-test.sh [image]
set -euo pipefail

image="${1:-tooling:dev}"
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
chmod 0777 "$out"
here="$(cd "$(dirname "$0")" && pwd)"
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

# The rendered PDFs must also pass pdfcheck (widows, orphans, stranded headings,
# near-empty pages), built from this repo so the check is the current one.
check_image="tooling-pdfcheck:md2pdf-smoke"
docker build -q -t "$check_image" "$here/../pdfcheck" >/dev/null
trap 'rm -rf "$out"; docker rmi "$check_image" >/dev/null 2>&1 || true' EXIT
docker run --rm -v "$out:/work:ro" "$check_image" --max-pages 2 cv.pdf report.pdf \
  || { echo "FAIL: pdfcheck found a layout problem in the rendered PDFs" >&2; exit 1; }

echo "smoke test passed"
