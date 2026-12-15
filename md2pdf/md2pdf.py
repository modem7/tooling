#!/usr/bin/env python3
"""Markdown to PDF: pandoc renders HTML, headless Chromium prints it.

    md2pdf cv.md
    md2pdf --theme cv --max-pages 2 cv.md letter.md -o out/
    md2pdf --theme default --page-numbers docs/
"""
import argparse
import html
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HOME = Path(os.environ.get("MD2PDF_HOME", Path(__file__).resolve().parent))
THEMES = HOME / "themes"
TEMPLATE = HOME / "templates" / "page.html"
PANDOC_FROM = "gfm+smart+yaml_metadata_block"

FOOTER = (
    '<div style="width:100%;font-size:8pt;color:#555;text-align:center;'
    'font-family:Carlito,Arial,sans-serif;"><span class="pageNumber"></span>'
    ' / <span class="totalPages"></span></div>'
)


def die(msg, code=1):
    print(f"md2pdf: {msg}", file=sys.stderr)
    sys.exit(code)


def parse_args(argv):
    p = argparse.ArgumentParser(prog="md2pdf", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("inputs", nargs="+", type=Path, help="Markdown files, or folders of .md files")
    p.add_argument("-o", "--output", type=Path,
                   help="output folder, or a .pdf path when there is a single input file")
    p.add_argument("-t", "--theme", default="default",
                   help="built-in theme (%s) or path to a .css file (default: %%(default)s)"
                   % ", ".join(sorted(f.stem for f in THEMES.glob("*.css"))))
    p.add_argument("--css", type=Path, action="append", default=[],
                   help="extra stylesheet applied after the theme (repeatable)")
    p.add_argument("--paper", default="A4", help="A4, A5, Letter, Legal... (default: %(default)s)")
    p.add_argument("--margin", default="18mm", help="page margin (default: %(default)s)")
    p.add_argument("--page-numbers", action="store_true", help="add 'n / total' to the footer")
    p.add_argument("--max-pages", type=int, metavar="N",
                   help="fail, and keep no PDF, if a document runs over N pages")
    return p.parse_args(argv)


def theme_css(theme):
    path = Path(theme)
    if path.suffix != ".css":
        path = THEMES / f"{theme}.css"
    if not path.is_file():
        die(f"theme not found: {theme}")
    return path.read_text(encoding="utf-8")


def collect(inputs):
    files = []
    for item in inputs:
        if item.is_dir():
            found = sorted(p for p in item.iterdir() if p.suffix.lower() in (".md", ".markdown"))
            if not found:
                die(f"no Markdown files in {item}")
            files += found
        elif item.is_file():
            files.append(item)
        else:
            die(f"not found: {item}")
    return files


def destination(src, output, single):
    if output is None:
        return src.with_suffix(".pdf")
    if single and output.suffix.lower() == ".pdf":
        output.parent.mkdir(parents=True, exist_ok=True)
        return output
    output.mkdir(parents=True, exist_ok=True)
    return output / f"{src.stem}.pdf"


def to_html(src, css):
    cmd = ["pandoc", "-f", PANDOC_FROM, "-t", "html5", "--standalone",
           f"--template={TEMPLATE}", "-M", f"pagetitle={src.stem}", str(src)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode:
        die(f"pandoc failed on {src}:\n{res.stderr.strip()}")
    base = f'<base href="{html.escape(src.resolve().parent.as_uri())}/">'
    return res.stdout.replace("<!--BASE-->", base).replace("<!--CSS-->", css)


def pdf_pages(pdf):
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        if line.startswith("Pages:"):
            return int(line.split()[1])
    die(f"could not read the page count of {pdf}")


def main(argv=None):
    args = parse_args(argv)
    from playwright.sync_api import sync_playwright

    base_css = theme_css(args.theme)
    extra = "\n".join(c.read_text(encoding="utf-8") for c in args.css)
    css = f"{base_css}\n{extra}"
    files = collect(args.inputs)
    failed = 0

    with sync_playwright() as pw:
        # The sandbox needs kernel features containers rarely grant. JavaScript is
        # switched off below, so raw HTML in a Markdown file cannot run code.
        browser = pw.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(java_script_enabled=False)
        for src in files:
            dest = destination(src, args.output, len(files) == 1)
            page = ctx.new_page()
            with tempfile.TemporaryDirectory() as tmp:
                doc = Path(tmp) / "doc.html"
                doc.write_text(to_html(src, css), encoding="utf-8")
                page.goto(doc.as_uri())
                page.pdf(path=str(dest), format=args.paper, print_background=True,
                         margin=dict(top=args.margin, bottom=args.margin,
                                     left=args.margin, right=args.margin),
                         display_header_footer=args.page_numbers,
                         header_template="<span></span>", footer_template=FOOTER)
            page.close()
            pages = pdf_pages(dest)
            if args.max_pages is not None and pages > args.max_pages:
                dest.unlink()
                print(f"FAIL {src}: {pages} pages, limit {args.max_pages}", file=sys.stderr)
                failed += 1
                continue
            print(f"{src} -> {dest} ({pages} page{'s' if pages != 1 else ''})")
        browser.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
