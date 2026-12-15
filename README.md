# tooling

[![ci](https://github.com/modem7/tooling/actions/workflows/ci.yml/badge.svg)](https://github.com/modem7/tooling/actions/workflows/ci.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

Small, self-contained tools and Docker images I use across my other projects. Each tool does one job, runs from a container, and needs nothing installed except Docker.

## Tools

| Tool | What it does | Image |
| --- | --- | --- |
| [md2pdf](#md2pdf) | Turns Markdown into PDF, with a theme that matches [cv-template](https://github.com/modem7/cv-template) | `ghcr.io/modem7/tooling` |

More will be added here as they appear. Each gets its own section below.

## md2pdf

Pandoc renders the Markdown to HTML and headless Chromium prints it, with the same Carlito fonts and navy accent as cv-template.

### Quick start

```bash
docker run --rm -v "$PWD:/work" ghcr.io/modem7/tooling:latest report.md
```

`report.pdf` appears next to `report.md`. If your user id is not 1000, add `--user "$(id -u):$(id -g)"` so the file is yours.

On Windows PowerShell:

```powershell
docker run --rm -v "${PWD}:/work" ghcr.io/modem7/tooling:latest report.md
```

On Windows cmd:

```bat
docker run --rm -v "%cd%:/work" ghcr.io/modem7/tooling:latest report.md
```

### Usage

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
docker run --rm -v "$PWD:/work" ghcr.io/modem7/tooling --theme cv --max-pages 2 cv.md -o out/
```

```bash
docker run --rm -v "$PWD:/work" ghcr.io/modem7/tooling --page-numbers docs/ -o out/
```

### Themes

| Theme | For |
| --- | --- |
| `default` | General documents: headings, tables, code blocks, quotes |
| `cv` | CVs and cover letters: one column, `# Name`, a contact line straight under it, uppercase `##` sections, `###` roles |

See [examples/cv.md](examples/cv.md) and [examples/report.md](examples/report.md). A YAML front matter block (`title`, `author`) sets the PDF's title and author. Relative image paths resolve from the Markdown file's folder.

### Safety

Chromium runs with JavaScript off, so raw HTML in a Markdown file cannot execute code. Remote images and fonts are still fetched. The container runs as a non-root user.

## Adding a tool

Keep each tool small and self-contained, with its own entry in the table above and its own section. A tool that ships as an image needs a smoke test in `scripts/` that CI runs. Today the repo is flat: `md2pdf.py`, `themes/` and `templates/` belong to md2pdf, and the root `Dockerfile` builds it.

## Build and test

```bash
docker build -t tooling:dev .
```

```bash
scripts/smoke-test.sh tooling:dev
```

CI builds the image and runs the smoke test on every pull request. Pushing a `v*` tag publishes `ghcr.io/modem7/tooling:<version>` and `:latest`; the image covers whatever the repo holds at that tag.

## Licence

[MIT](LICENSE)
