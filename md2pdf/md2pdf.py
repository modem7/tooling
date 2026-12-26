#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Markdown to PDF: pandoc renders HTML, headless Chromium prints it.

    md2pdf cv.md
    md2pdf --theme cv --max-pages 2 cv.md letter.md -o out/
    md2pdf --theme wzd --page-numbers briefing.md
    md2pdf --list-themes
"""
import argparse
import html
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HOME = Path(os.environ.get("MD2PDF_HOME", Path(__file__).resolve().parent))
THEMES = HOME / "themes"
TEMPLATE = HOME / "templates" / "page.html"
PANDOC_FROM = "gfm+yaml_metadata_block"

# A paragraph ending in a colon, straight before a list, code block or table: themes can keep it with that block
LEAD_IN = re.compile(r"<p>((?:(?!</p>)[\s\S])*:(?:</strong>)?)</p>(\s*<(?:pre|ul|ol|table))")

DEFAULT_THEME = "default"
DEFAULT_MARGIN = "18mm"
DEFAULT_FOOTER = "{page} / {pages}"
DEFAULT_FOOTER_STYLE = "font:8pt Carlito,Arial,sans-serif;color:#555"


def die(msg, code=1):
    print(f"md2pdf: {msg}", file=sys.stderr)
    sys.exit(code)


def parse_args(argv):
    p = argparse.ArgumentParser(prog="md2pdf", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("inputs", nargs="*", type=Path, help="Markdown files, or folders of .md files")
    p.add_argument("-o", "--output", type=Path,
                   help="output folder, or a .pdf path when there is a single input file")
    p.add_argument("-t", "--theme", default=DEFAULT_THEME,
                   help="built-in theme (%s) or path to a .css file (default: %%(default)s)"
                   % ", ".join(theme_names()))
    p.add_argument("--list-themes", action="store_true", help="list the built-in themes and exit")
    p.add_argument("--css", type=Path, action="append", default=[],
                   help="extra stylesheet applied after the theme (repeatable)")
    p.add_argument("--paper", default="A4", help="A4, A5, Letter, Legal... (default: %(default)s)")
    p.add_argument("--margin", default=None,
                   help="page margin, CSS style: 1 to 4 values (default: the theme's, else %s)" % DEFAULT_MARGIN)
    p.add_argument("--page-numbers", action="store_true",
                   help="add a footer with the page number (the theme sets its wording)")
    p.add_argument("--footer", metavar="TEXT",
                   help="footer text; {page} and {pages} are the page number and the page count")
    p.add_argument("--max-pages", type=int, metavar="N",
                   help="fail, and keep no PDF, if a document runs over N pages")
    args = p.parse_args(argv)
    if args.list_themes:
        return args
    if not args.inputs:
        p.error("the following arguments are required: inputs")
    return args


def theme_names():
    """Built-in themes: each folder of themes/ that holds a theme.css."""
    return sorted(d.name for d in THEMES.iterdir() if (d / "theme.css").is_file())


def load_theme(theme):
    """Return (css, settings). A built-in name, or a path to a .css file with no settings."""
    if theme.lower().endswith(".css") or os.sep in theme or "/" in theme:
        path = Path(theme)
        if not path.is_file():
            die(f"theme file not found: {theme}")
        folder, settings = path.resolve().parent, {}
    else:
        if theme not in theme_names():
            die(f"unknown theme '{theme}'; available: {', '.join(theme_names())}"
                " (or give the path to a .css file)")
        folder = THEMES / theme
        path = folder / "theme.css"
        meta = folder / "theme.json"
        settings = json.loads(meta.read_text(encoding="utf-8")) if meta.is_file() else {}
    css = path.read_text(encoding="utf-8").replace("{{THEME_DIR}}", folder.as_uri())
    return css, settings


def list_themes():
    for name in theme_names():
        meta = THEMES / name / "theme.json"
        desc = json.loads(meta.read_text(encoding="utf-8")).get("description", "") if meta.is_file() else ""
        marker = " (default)" if name == DEFAULT_THEME else ""
        print(f"{name}{marker}: {desc}" if desc else f"{name}{marker}")


def parse_margin(text):
    """CSS-style margin (1 to 4 values) as the dict Chromium takes."""
    v = text.split()
    if not 1 <= len(v) <= 4:
        die(f"bad margin '{text}': give 1 to 4 values, such as 16mm or '16mm 16mm 18mm'")
    top, right, bottom, left = (v * 4)[:4] if len(v) == 1 else (
        v[0], v[1], v[2] if len(v) > 2 else v[0], v[3] if len(v) > 3 else v[1])
    return dict(top=top, right=right, bottom=bottom, left=left)


def footer_html(text, style):
    """Footer for Chromium: the text escaped, with {page} and {pages} as its page counters."""
    body = (html.escape(text, quote=False)
            .replace("{page}", '<span class="pageNumber"></span>')
            .replace("{pages}", '<span class="totalPages"></span>'))
    return f'<div style="width:100%;text-align:center;{style}">{body}</div>'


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


def to_html(src, css, smart=True):
    # Smart typography (curly quotes, dashes) is on unless the theme turns it off
    cmd = ["pandoc", "-f", PANDOC_FROM + ("+smart" if smart else ""), "-t", "html5", "--standalone",
           f"--template={TEMPLATE}", "-M", f"pagetitle={src.stem}", str(src)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode:
        die(f"pandoc failed on {src}:\n{res.stderr.strip()}")
    base = f'<base href="{html.escape(src.resolve().parent.as_uri())}/">'
    body = LEAD_IN.sub(r'<p class="lead">\1</p>\2', res.stdout)
    return body.replace("<!--BASE-->", base).replace("<!--CSS-->", css)


def pdf_pages(pdf):
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        if line.startswith("Pages:"):
            return int(line.split()[1])
    die(f"could not read the page count of {pdf}")


def main(argv=None):
    args = parse_args(argv)
    if args.list_themes:
        list_themes()
        return 0
    from playwright.sync_api import sync_playwright

    base_css, settings = load_theme(args.theme)
    show_footer = args.page_numbers or args.footer is not None
    footer = footer_html(args.footer if args.footer is not None
                         else settings.get("footer", DEFAULT_FOOTER),
                         settings.get("footer_style", DEFAULT_FOOTER_STYLE))
    margins = parse_margin(args.margin or settings.get("margin", DEFAULT_MARGIN))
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
                doc.write_text(to_html(src, css, settings.get("smart", True)), encoding="utf-8")
                page.goto(doc.as_uri())
                page.pdf(path=str(dest), format=args.paper, print_background=True,
                         margin=margins,
                         display_header_footer=show_footer,
                         header_template="<span></span>", footer_template=footer)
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
