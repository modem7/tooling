#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)

# Build checks for the image: usage diagram-render/smoke-test.sh [image]
set -euo pipefail

image="${1:-tooling-diagram-render:dev}"
here="$(cd "$(dirname "$0")" && pwd)"
out="$(mktemp -d)"
# Files made by the container belong to uid 1000, which is not always the caller,
# so the container empties the folder before it is removed.
cleanup() {
  docker run --rm -v "$out:/out" --entrypoint sh "$image" -c 'rm -rf /out/* /out/.[!.]*' >/dev/null 2>&1 || true
  rm -rf "${out:?}"
}
trap cleanup EXIT
chmod 0777 "$out"
# No network: proves Mermaid is bundled and nothing is fetched while rendering.
run() { docker run --rm --network none -v "$here/examples:/work:ro" -v "$out:/out" "$image" "$@"; }
fail() { echo "FAIL: $*" >&2; exit 1; }
status() { local rc=0; "$@" >/dev/null 2>&1 || rc=$?; echo "$rc"; }

# Good input renders to real SVG and PNG, for all three input types.
run flow.mmd sequence.mmd box.html shapes.svg -o /out/a
for f in flow sequence shapes; do
  grep -q '<svg' "$out/a/$f.svg" || fail "$f.svg is not SVG"
  [ "$(head -c 4 "$out/a/$f.png" | tail -c 3)" = "PNG" ] || fail "$f.png is not a PNG"
done
[ -s "$out/a/box.png" ] || fail "box.png missing"
[ ! -e "$out/a/box.svg" ] || fail "HTML must not produce SVG"

# Markdown: each mermaid fence becomes its own numbered diagram; other fences are ignored.
run doc.md -o /out/md
for f in doc-1.svg doc-1.png doc-2.svg; do [ -s "$out/md/$f" ] || fail "$f missing from doc.md"; done
[ ! -e "$out/md/doc-3.svg" ] || fail "a non-mermaid fence was rendered"

# HTML is cropped to its content, not the 1200 px viewport (PNG width is bytes 17-20).
width=$(od -An -tu1 -j16 -N4 "$out/a/box.png" | awk '{print $1*16777216+$2*65536+$3*256+$4}')
[ "$width" -lt 1600 ] || fail "box.png is $width px wide; expected a crop to content"

# Deterministic: a second render is byte-identical.
run flow.mmd sequence.mmd -o /out/b
for f in flow.svg flow.png sequence.svg; do
  cmp -s "$out/a/$f" "$out/b/$f" || fail "$f differs between two renders"
done

# Options: scale doubles the pixels; a theme and background are applied.
run --format png --scale 1 flow.mmd -o /out/s1
cmp -s "$out/a/flow.png" "$out/s1/flow.png" && fail "--scale had no effect"
run --format svg --theme dark --background '#101418' flow.mmd -o /out/dark
grep -q '#101418' "$out/dark/flow.svg" || fail "--background not applied"

# HTML may load files (control.html is a missing file: a blocked one looks the same) from its own folder, but not from outside it.
run --format png sub/inside.html sub/up.html sub/control.html -o /out/files
cmp -s "$out/files/up.png" "$out/files/control.png" || fail "HTML loaded a file from outside its folder"
cmp -s "$out/files/inside.png" "$out/files/up.png" && fail "HTML could not load a file from its own folder"

# --check passes on good input and writes nothing.
run --check flow.mmd sequence.mmd box.html shapes.svg
[ "$(status run --check flow.mmd -o /out/x)" = 2 ] || fail "--check with -o should be a usage error"

# Bad input fails with status 1 and leaves no output.
[ "$(status run --check bad.mmd)" = 1 ] || fail "--check bad.mmd should exit 1"
[ "$(status run --check bad-doc.md)" = 1 ] || fail "--check bad-doc.md should exit 1"
[ "$(status run --check broken.svg)" = 1 ] || fail "--check broken.svg should exit 1"
[ "$(status run bad.mmd -o /out/bad)" = 1 ] || fail "rendering bad.mmd should exit 1"
ls "$out/bad"/* >/dev/null 2>&1 && fail "output was kept for bad.mmd"

# A good file next to a bad one: the good one is still written, status is 1.
[ "$(status run flow.mmd bad.mmd -o /out/mixed)" = 1 ] || fail "mixed run should exit 1"
[ -s "$out/mixed/flow.svg" ] || fail "good file was not rendered in a mixed run"

# Usage errors exit 2.
[ "$(status run --format gif flow.mmd)" = 2 ] || fail "bad --format should exit 2"
[ "$(status run missing.mmd)" = 2 ] || fail "missing file should exit 2"
[ "$(status run notes.txt)" = 2 ] || fail "unsupported type should exit 2"

echo "smoke test passed"
