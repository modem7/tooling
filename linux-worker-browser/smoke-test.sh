#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)

# Build checks for the image: usage linux-worker-browser/smoke-test.sh [image]
# Runs the image the way the claude-worker does: --cap-drop ALL, no-new-privileges.
set -euo pipefail

image="${1:-tooling-linux-worker-browser:dev}"
job="$(mktemp -d)"
cleanup() {
  docker run --rm -v "$job:/work" --entrypoint sh "$image" -c 'rm -rf /work/* /work/.[!.]* 2>/dev/null; true' >/dev/null 2>&1 || true
  rm -rf "$job" 2>/dev/null || true
}
trap cleanup EXIT
chmod 0777 "$job"
fail() { echo "FAIL: $*" >&2; exit 1; }
run() {
  docker run --rm --cap-drop ALL --security-opt no-new-privileges --memory 4g --pids-limit 512 \
    -v "$job:/work" "$image" "$@"
}

run grep -q '^CapEff:[[:space:]]*0*$' /proc/self/status || fail "capabilities were not dropped"

# The base image's tools are still there.
for t in uv pdftotext python3 git bash; do
  run sh -c "command -v $t >/dev/null" || fail "missing tool: $t"
done

# Chromium prints a PDF with no capabilities, and the text can be read back.
cat >"$job/print.py" <<'PY'
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    b = pw.chromium.launch()
    p = b.new_page()
    p.set_content("<h1>hello from chromium</h1>")
    p.pdf(path="/work/out.pdf")
    b.close()
PY
run /opt/playwright/bin/python print.py || fail "Chromium did not print a PDF"
run pdftotext out.pdf - | grep -q "hello from chromium" || fail "PDF text not readable"

# A script that pins another Playwright version still finds the browser through ~/.cache.
run sh -c 'ls -d "$HOME"/.cache/ms-playwright/chromium_headless_shell-*' >/dev/null || fail "no browser under ~/.cache/ms-playwright"

echo "smoke test passed"
