# md2pdf

Turns Markdown into PDF. Pandoc renders the Markdown to HTML and headless Chromium prints it, with the same Carlito fonts and navy accent as [cv-template](https://github.com/modem7/cv-template). Nothing to install except Docker.

## Quick start

```bash
docker run --rm -v "$PWD:/work" ghcr.io/modem7/tooling-md2pdf:latest report.md
```

`report.pdf` appears next to `report.md`. If your user id is not 1000, add `--user "$(id -u):$(id -g)"` so the file is yours.

On Windows PowerShell:

```powershell
docker run --rm -v "${PWD}:/work" ghcr.io/modem7/tooling-md2pdf:latest report.md
```

On Windows cmd:

```bat
docker run --rm -v "%cd%:/work" ghcr.io/modem7/tooling-md2pdf:latest report.md
```

## Usage

```text
md2pdf [options] INPUT [INPUT ...]
```

Each input is a Markdown file, or a folder whose `.md` files are all converted.

| Option | Meaning |
| --- | --- |
| `-o, --output PATH` | Output folder, or a `.pdf` path for a single input. Default: beside the input |
| `-t, --theme NAME` | `default` or `cv`, or a path to your own `.css` file |
| `--css FILE` | Extra stylesheet applied after the theme (repeatable) |
| `--paper NAME` | `A4` (default), `Letter`, `A5`, `Legal` and so on |
| `--margin SIZE` | Page margin, default `18mm` |
| `--page-numbers` | Add "n / total" to the footer |
| `--max-pages N` | Fail, and keep no PDF, when a document runs over N pages |

Examples:

```bash
docker run --rm -v "$PWD:/work" ghcr.io/modem7/tooling-md2pdf --theme cv --max-pages 2 cv.md -o out/
```

```bash
docker run --rm -v "$PWD:/work" ghcr.io/modem7/tooling-md2pdf --page-numbers docs/ -o out/
```

## Themes

| Theme | For |
| --- | --- |
| `default` | General documents: headings, tables, code blocks, quotes |
| `cv` | CVs and cover letters: one column, `# Name`, a contact line straight under it, uppercase `##` sections, `###` roles |

See [examples/cv.md](examples/cv.md) and [examples/report.md](examples/report.md). A YAML front matter block (`title`, `author`) sets the PDF's title and author. Relative image paths resolve from the Markdown file's folder.

## Safety

Chromium runs with JavaScript off, so raw HTML in a Markdown file cannot execute code. Remote images and fonts are still fetched. The container runs as a non-root user.

## Build and test

```bash
docker build -t tooling:dev md2pdf
```

```bash
md2pdf/smoke-test.sh tooling:dev
```

The smoke test renders the examples, then runs [pdfcheck](../pdfcheck/) on the PDFs (it builds that image from `pdfcheck/`, so it needs the whole repo checked out). CI builds the image from this folder and runs the smoke test on every pull request. Pushing a `md2pdf-v<version>` tag, for example `md2pdf-v0.1.1`, publishes `ghcr.io/modem7/tooling-md2pdf:<version>` and `:latest`.

## Files

| Path | Purpose |
| --- | --- |
| `md2pdf.py` | The converter |
| `themes/` | `default.css` and `cv.css` |
| `templates/page.html` | Pandoc HTML template |
| `Dockerfile`, `requirements.txt` | The image; Playwright is pinned in `requirements.txt` |
| `examples/` | Fictional sample documents |
| `smoke-test.sh` | Build check that CI runs |

Back to the [tool index](../README.md).
