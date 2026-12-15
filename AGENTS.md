# Agent notes

Collection of small, self-contained tools and Docker images. The first tool is md2pdf (`md2pdf.py`: pandoc to HTML, Chromium to PDF); more will follow, each with its own README section and smoke test.

- md2pdf is one script: `md2pdf.py`. Themes live in `themes/`, the pandoc template in `templates/`.
- Keep the CV theme visually in step with `modem7/cv-template` (Carlito, 10.5pt, navy `1F3864`, one column).
- Chromium runs with JavaScript disabled on purpose; do not turn it on.
- Test: `docker build -t tooling:dev . && scripts/smoke-test.sh tooling:dev`.
- Changes go through a pull request; the default branch is `master`. Releases are `v*` tags that publish to GHCR; ask before tagging.
- Never add personal data to `examples/`; every name and number there is fictional.
