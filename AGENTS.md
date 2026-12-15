# Agent notes

Collection of small, self-contained tools and Docker images. Each tool lives in its own folder with its own `README.md`; the root `README.md` is the index. Add a row there for every new tool.

## md2pdf (`md2pdf/`)

- Pandoc to HTML, Chromium to PDF. One script, `md2pdf/md2pdf.py`; themes in `md2pdf/themes/`, pandoc template in `md2pdf/templates/`.
- Keep the CV theme visually in step with `modem7/cv-template` (Carlito, 10.5pt, navy `1F3864`, one column).
- Chromium runs with JavaScript disabled on purpose; do not turn it on.
- Test: `docker build -t tooling:dev md2pdf && md2pdf/smoke-test.sh tooling:dev`.
- Never add personal data to `md2pdf/examples/`; every name and number there is fictional.

## pdfcheck (`pdfcheck/`)

- PDF layout checker: poppler plus Python on a slim base, no browser. One script, `pdfcheck/pdfcheck.py`; it only reads the PDFs.
- The heuristics are documented in its README with their limits; change the README when you change a heuristic.
- `pdfcheck/fixtures.py` writes the fictional test PDFs (stdlib only, Courier). Never test against real documents, and never commit a PDF made from personal data.
- Test: `docker build -t tooling-pdfcheck:dev pdfcheck && pdfcheck/smoke-test.sh tooling-pdfcheck:dev`.

## Repo

- Changes go through a pull request; the default branch is `master`.
- One monorepo, one Docker image per tool. Each tool folder has a `Dockerfile`, a `smoke-test.sh` that takes an image name, and a `README.md`; CI discovers tools by their `Dockerfile` and builds and tests each one.
- Releases are per tool: a `<tool>-v<version>` tag (for example `md2pdf-v0.1.1`) builds `<tool>/` and publishes `ghcr.io/modem7/tooling-<tool>`. `v0.1.0` predates this and was published as `ghcr.io/modem7/tooling`. Ask before tagging.
