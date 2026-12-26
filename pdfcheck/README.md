# pdfcheck

Checks the layout of a finished PDF: page count, widows, orphans, a heading stranded at the foot of a page, and near-empty pages. It reads the PDF with poppler and never writes to it. Nothing to install except Docker, and no browser, so the image is small.

## Quick start

```bash
docker run --rm -v "$PWD:/work:ro" ghcr.io/modem7/tooling-pdfcheck:latest report.pdf
```

```text
report.pdf: FAIL (3 pages)
  [heading] heading alone at the foot of page 1, its text starts page 2: "Results"
```

Exit status: `0` clean, `1` a check failed, `2` a file could not be read. A bad file never counts as a pass.

On Windows PowerShell use `-v "${PWD}:/work:ro"`; on cmd, `-v "%cd%:/work:ro"`.

## Usage

```text
pdfcheck [options] FILE.pdf [FILE.pdf ...]
```

| Option | Meaning |
| --- | --- |
| `--max-pages N` | Fail when a PDF has more than N pages |
| `--min-pages N` | Fail when a PDF has fewer than N pages |
| `--min-fill F` | A page whose text spans less than this fraction of its height is nearly empty. Default `0.08` |
| `--skip CHECK` | Turn a check off: `widow`, `orphan`, `heading` or `empty`. Repeatable |
| `--json` | Print one JSON document instead of the report |

The JSON has `ok` and a `files` list; each file has `file`, `pages`, `ok`, `error` and `findings`, and each finding has `check` (`max-pages`, `min-pages`, `widow`, `orphan`, `heading` or `empty`), `page`, `message` and, where there is text to show, `text`.

Check a folder of PDFs against a two-page limit:

```bash
docker run --rm -v "$PWD:/work:ro" ghcr.io/modem7/tooling-pdfcheck --max-pages 2 out/*.pdf
```

Run it after [md2pdf](../md2pdf/) to hold a rendered CV to the same rules:

```bash
docker run --rm -v "$PWD:/work" ghcr.io/modem7/tooling-md2pdf --theme cv cv.md -o out/ \
  && docker run --rm -v "$PWD:/work:ro" ghcr.io/modem7/tooling-pdfcheck --max-pages 2 out/cv.pdf
```

## What each check means

| Check | Fails when |
| --- | --- |
| `max-pages`, `min-pages` | The page count is outside the limit |
| `heading` | The last paragraph on a page looks like a heading and another page follows |
| `orphan` | The last paragraph on a page is a single line and the paragraph carries on over the page |
| `widow` | The first paragraph on a page is a single line that finishes a paragraph begun on the page before |
| `empty` | A page has no text, or its text spans under `--min-fill` of the page height. A single line spilling onto a new page is the usual cause |

Running headers, footers and page numbers are ignored: text in the top or bottom 12% of a page that repeats on another page, or that is only a page number.

## How it works, and where it is wrong

A PDF holds positioned text, not paragraphs, so the checker rebuilds them. `pdftohtml -xml` gives every text run with its position, size and whether it is bold. Runs on one baseline form a line. Lines whose spacing is under 1.75 times the font size, with the same size and weight, form a paragraph. The body size is the one with the most characters, not counting monospace text when the document also has proportional text (that is code, which is never a heading and never carries a paragraph on). A line that starts where a table column starts on the page is a table cell, not prose.

- **Heading**: a paragraph of at most two lines and sixteen words that is larger than the body text by at least 1pt, or bold, or in capitals. Bold or capitals do not count if the text ends in a full stop, comma or similar.
- **Carries on**: the next page's first line is not a bullet, a heading or a different size, and either starts in lower case, or the line before it does not end a sentence (`. ! ? … :`), or the line before it runs to within 10% of the body's right margin.

Known limits:

- **A widow after a finished sentence is missed** when the line before it ends in a full stop, is short and the widow starts with a capital. Nothing in the file tells that apart from a one-line paragraph. An orphan is missed in the same way.
- **Bold headings at body size** are found only if the whole line is bold. A heading in the same weight and size as the text, with no capitals, is not found.
- **Tables, columns and side panels** are not paragraphs. A line whose runs sit far apart is treated as a table row and skipped, so splits inside tables and between columns go unreported. Pages with two columns may be read in the wrong order.
- **Spacing outside the usual range** (leading over 1.75 times the font size, such as double spacing) makes every line its own paragraph. Expect false orphans and widows; use `--skip`.
- **Deliberate breaks** are not distinguished from accidental ones. A title page that holds only a heading, or a short last page, fails; use `--skip heading` or `--skip empty`.
- **Scanned or image-only pages** have no text. They are reported as empty pages, and no other check can run on them.
- **Text drawn as outlines** has no characters to read, so it is invisible to the checker.
- Font sizes are whole points, and the right-margin test is a guess from the document's own wrapped lines, so it needs at least three of them.

It is a screen for the common mistakes, not a proof. Open the PDF if it matters.

## Testing

```bash
docker build -t tooling-pdfcheck:dev pdfcheck && pdfcheck/smoke-test.sh tooling-pdfcheck:dev
```

The smoke test builds fictional PDFs with `fixtures.py`, which has no dependencies and writes the PDF syntax itself, using Courier so every line wraps the same everywhere. It checks that the clean PDF passes and that each bad one (over the page limit, a stranded heading, an orphan, a widow, a near-empty page) fails with exactly its own check, that `--skip` works, that a missing file gives exit 2, that the files are unchanged and that the image does not run as root.

## Licence

[AGPL-3.0-or-later](../LICENSE), see [NOTICE](../NOTICE)
