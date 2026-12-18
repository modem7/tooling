# md2pdf

Turns Markdown into PDF. Pandoc renders the Markdown to HTML and headless Chromium prints it. Pick a look with `--theme`: the default is plain and navy, `cv` matches [cv-template](https://github.com/modem7/cv-template), and `wzd` is the World Zombie Day: London house style. Nothing to install except Docker.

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
md2pdf --list-themes
```

Each input is a Markdown file, or a folder whose `.md` files are all converted.

| Option | Meaning |
| --- | --- |
| `-o, --output PATH` | Output folder, or a `.pdf` path for a single input. Default: beside the input |
| `-t, --theme NAME` | A built-in theme (see [Themes](#themes); default `default`), or a path to your own `.css` file. An unknown name fails and lists the themes |
| `--list-themes` | Print the built-in themes and exit |
| `--css FILE` | Extra stylesheet applied after the theme (repeatable) |
| `--paper NAME` | `A4` (default), `Letter`, `A5`, `Legal` and so on |
| `--margin SIZE` | Page margin, default `18mm` |
| `--page-numbers` | Add a footer with the page number. Each theme sets its wording: `n / total` for most, `World Zombie Day: London · page n of total` for `wzd` |
| `--footer TEXT` | Footer text instead (implies a footer). `{page}` and `{pages}` are the page number and count |
| `--max-pages N` | Fail, and keep no PDF, when a document runs over N pages |

Examples:

```bash
docker run --rm -v "$PWD:/work" ghcr.io/modem7/tooling-md2pdf --theme cv --max-pages 2 cv.md -o out/
```

```bash
docker run --rm -v "$PWD:/work" ghcr.io/modem7/tooling-md2pdf --page-numbers docs/ -o out/
```

## Themes

`docker run --rm ghcr.io/modem7/tooling-md2pdf --list-themes` prints them.

| Theme | For |
| --- | --- |
| `default` | General documents: headings, tables, code blocks, quotes. The default when `--theme` is not given |
| `cv` | CVs and cover letters: one column, `# Name`, a contact line straight under it, uppercase `##` sections, `###` roles |
| `wzd` | [World Zombie Day: London](https://worldzombieday.co.uk) briefings and guides: Grandstander caps headings, Raleway body, blood-red accents, brain mark and a slab rule under the `#` title, `---` as hand-cut slabs, `World Zombie Day: London · page n of total` footer |

See [examples/cv.md](examples/cv.md), [examples/report.md](examples/report.md) and [examples/briefing.md](examples/briefing.md). A YAML front matter block (`title`, `author`) sets the PDF's title and author. Relative image paths resolve from the Markdown file's folder.

The `wzd` fonts (Grandstander and Raleway) and the brain mark are bundled in `themes/wzd/`, so it renders the same on any machine. Both fonts are under the SIL Open Font License; the licences sit beside them. The brain mark is World Zombie Day artwork: use the theme for that event's documents only.

### Add a theme

A theme is a folder in `themes/`. Make `themes/<name>/` with:

| File | Needed | Purpose |
| --- | --- | --- |
| `theme.css` | yes | The stylesheet. Write `{{THEME_DIR}}` wherever it needs a file from the folder, for example `url({{THEME_DIR}}/font.woff2)`; it becomes the folder's `file://` address. Keep fonts and images in the folder: the browser blocks other network use |
| `theme.json` | no | `description` (shown by `--list-themes`), `footer` (text with `{page}` and `{pages}`) and `footer_style` (inline CSS for the footer) |

Nothing else changes: the Dockerfile copies `themes/`, `--list-themes` and the error message find the folder by itself, and the smoke test renders `examples/report.md` with every theme it lists and runs pdfcheck on the result. Add a sample to `examples/` when the theme needs a particular document shape, add a row to the table above, and keep every name in it fictional.

You can also pass `--theme path/to/my.css` without adding a folder; `{{THEME_DIR}}` then means that file's folder.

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
| `themes/<name>/` | One folder a theme: `theme.css`, optional `theme.json`, and any fonts or images it uses |
| `templates/page.html` | Pandoc HTML template |
| `Dockerfile`, `requirements.txt` | The image; Playwright is pinned in `requirements.txt` |
| `examples/` | Fictional sample documents |
| `smoke-test.sh` | Build check that CI runs |

Back to the [tool index](../README.md).
