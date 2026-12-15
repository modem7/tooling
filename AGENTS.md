# Agent notes

Docker image that converts Markdown to PDF (`md2pdf.py`: pandoc to HTML, Chromium to PDF).

- Single script: `md2pdf.py`. Themes live in `themes/`, the pandoc template in `templates/`.
- Keep the CV theme visually in step with `modem7/cv-template` (Carlito, 10.5pt, navy `1F3864`, one column).
- Chromium runs with JavaScript disabled on purpose; do not turn it on.
- Test: `docker build -t tooling:dev . && scripts/smoke-test.sh tooling:dev`.
- Changes go through a pull request; the default branch is `master`. Releases are `v*` tags that publish to GHCR; ask before tagging.
- Never add personal data to `examples/`; every name and number there is fictional.
