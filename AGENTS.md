# Agent notes

Collection of small, self-contained tools and Docker images. Each tool lives in its own folder with its own `README.md`; the root `README.md` is the index. Add a row there for every new tool.

## md2pdf (`md2pdf/`)

- Pandoc to HTML, Chromium to PDF. One script, `md2pdf/md2pdf.py`; themes in `md2pdf/themes/`, pandoc template in `md2pdf/templates/`.
- Keep the CV theme visually in step with `modem7/cv-template` (Carlito, 10.5pt, navy `1F3864`, one column).
- Chromium runs with JavaScript disabled on purpose; do not turn it on.
- Test: `docker build -t tooling:dev md2pdf && md2pdf/smoke-test.sh tooling:dev`.
- Never add personal data to `md2pdf/examples/`; every name and number there is fictional.

## Repo

- Changes go through a pull request; the default branch is `master`.
- Releases are `v*` tags that publish `ghcr.io/modem7/tooling-md2pdf` from `md2pdf/`; ask before tagging. Each tool gets its own image named `tooling-<tool>`; when a second image appears, give the tags a per-tool prefix.
