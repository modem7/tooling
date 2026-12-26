#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)

# Build checks for the image: usage md2pdf/smoke-test.sh [image]
set -euo pipefail

image="${1:-tooling:dev}"
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
chmod 0777 "$out"
here="$(cd "$(dirname "$0")" && pwd)"
run() { docker run --rm -v "$here/examples:/work:ro" -v "$out:/out" "$image" "$@"; }

# Themes: --list-themes names them, and an unknown name fails with the list.
themes="$(run --list-themes | cut -d: -f1 | cut -d' ' -f1)"
for t in default cv wzd; do
  grep -qx "$t" <<<"$themes" || { echo "FAIL: --list-themes does not list $t" >&2; exit 1; }
done
if err="$(run --theme no-such-theme report.md -o /out/bad 2>&1)"; then
  echo "FAIL: an unknown theme should have failed" >&2
  exit 1
fi
grep -q "unknown theme 'no-such-theme'; available: .*wzd" <<<"$err" \
  || { echo "FAIL: unknown-theme error does not list the themes: $err" >&2; exit 1; }

# Every built-in theme renders the generic report, with its page-number footer.
pdfs=()
for t in $themes; do
  mkdir -p "$out/$t" && chmod 0777 "$out/$t"  # the container user may differ from the host user
  run --theme "$t" --page-numbers report.md -o "/out/$t"
  pdfs+=("$t/report.pdf")
done
# Each theme's own example document.
run --theme cv --max-pages 2 cv.md -o /out
run --theme wzd --page-numbers briefing.md -o /out
pdfs+=(cv.pdf briefing.pdf)

for f in "${pdfs[@]}"; do
  [ "$(head -c 4 "$out/$f" )" = "%PDF" ] || { echo "FAIL: $f is not a PDF" >&2; exit 1; }
done

# The wzd theme must really use its own fonts and footer, not fall back to Carlito.
fonts="$(docker run --rm -v "$out:/work:ro" --entrypoint pdffonts "$image" briefing.pdf)"
grep -q "Grandstander" <<<"$fonts" || { echo "FAIL: wzd did not embed Grandstander" >&2; exit 1; }
grep -q "Raleway" <<<"$fonts" || { echo "FAIL: wzd did not embed Raleway" >&2; exit 1; }
text="$(docker run --rm -v "$out:/work:ro" --entrypoint pdftotext "$image" briefing.pdf -)"
grep -q "World Zombie Day: London · page 1 of" <<<"$text" || { echo "FAIL: wzd footer missing" >&2; exit 1; }

# wzd keeps straight quotes, as the House PDFs do; the default theme still makes them curly.
grep -q '"break character"' <<<"$text" || { echo "FAIL: wzd should keep straight quotes" >&2; exit 1; }
run --theme default briefing.md -o /out/default
text="$(docker run --rm -v "$out:/work:ro" --entrypoint pdftotext "$image" default/briefing.pdf -)"
grep -q '“break character”' <<<"$text" || { echo "FAIL: default theme should use curly quotes" >&2; exit 1; }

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
docker run --rm -v "$out:/work:ro" "$check_image" --max-pages 2 "${pdfs[@]}" \
  || { echo "FAIL: pdfcheck found a layout problem in the rendered PDFs" >&2; exit 1; }

echo "smoke test passed"
