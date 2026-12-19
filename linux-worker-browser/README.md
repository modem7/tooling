# linux-worker-browser

The [linux-worker](../linux-worker/) image plus Playwright's Chromium headless shell and fonts, for claude-worker jobs that print PDFs (for example the `modem7/cv` letter and CV builds).

Image: `ghcr.io/modem7/tooling-linux-worker-browser`

## Contents

Everything in `linux-worker` (including `uv` and `poppler-utils`), plus:

- Playwright in its own venv at `/opt/playwright` (version in `requirements.txt`), with `chromium-headless-shell` in `/ms-playwright` (`PLAYWRIGHT_BROWSERS_PATH`).
- `~/.cache/ms-playwright` links to `/ms-playwright`, so a `uv run --script` that pins a different Playwright version still finds a browser.
- Fonts: Carlito (the metric-compatible Calibri the CV template uses), Liberation, Noto Color Emoji.

Runs as root with no capabilities, like the base image. Playwright starts Chromium with `--no-sandbox` by default, which the worker's containers need.

## Use with linux-run

```bash
linux-run --image ghcr.io/modem7/tooling-linux-worker-browser exec ID -- bash tests/test_letter.sh
```

Keep the Playwright pin in `requirements.txt` equal to the one your scripts pin; the browser build must match for the default lookup, and the `~/.cache` link is only the fallback.

## Test

```bash
docker build -t tooling-linux-worker-browser:dev linux-worker-browser && linux-worker-browser/smoke-test.sh tooling-linux-worker-browser:dev
```

The smoke test runs the image under the worker's flags (`--cap-drop ALL`, no-new-privileges), prints a PDF with Chromium and reads its text back with `pdftotext`.
