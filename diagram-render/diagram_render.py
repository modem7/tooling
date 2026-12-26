#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Render Mermaid, HTML and SVG diagrams to SVG and PNG with headless Chromium.

    diagram-render flow.mmd -o out/
    diagram-render --format svg,png --scale 3 --theme dark flow.mmd -o out/
    diagram-render --check docs/*.mmd
    diagram-render drawing.html drawing.svg -o out/

Exit status: 0 ok, 1 render or syntax failure, 2 usage error.
"""
import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from urllib.parse import unquote, urlparse
from pathlib import Path

HOME = Path(os.environ.get("DIAGRAM_RENDER_HOME", Path(__file__).resolve().parent))
MERMAID_JS = HOME / "mermaid.min.js"
THEMES = ("default", "dark", "forest", "neutral", "base")
# One font stack, installed in the image, so output does not depend on the host.
FONT = '"Liberation Sans", Arial, sans-serif'
MERMAID_EXT = {".mmd", ".mermaid"}
MARKDOWN_EXT = {".md", ".markdown"}
HTML_EXT = {".html", ".htm"}
SVG_EXT = {".svg"}


class Usage(Exception):
    pass


def err(msg):
    print(f"diagram-render: {msg}", file=sys.stderr)


def parse_args(argv):
    p = argparse.ArgumentParser(prog="diagram-render", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("inputs", nargs="+", type=Path,
                   help="Mermaid (.mmd, .mermaid), HTML (.html) or SVG (.svg) files, or folders of them")
    p.add_argument("-o", "--output", type=Path,
                   help="output folder, or a .svg or .png path when there is one input and one format")
    p.add_argument("-f", "--format", default="svg,png",
                   help="comma-separated: svg, png (default: %(default)s). HTML cannot become SVG")
    p.add_argument("--check", action="store_true",
                   help="only check the inputs; write nothing. Mermaid is parsed, SVG must be "
                        "well-formed XML, HTML must load")
    p.add_argument("-s", "--scale", type=float, default=2.0,
                   help="PNG pixel density (default: %(default)s)")
    p.add_argument("-b", "--background", default="white",
                   help="white (default), transparent, or a CSS colour such as '#101418'")
    p.add_argument("-t", "--theme", choices=THEMES, default="default",
                   help="Mermaid theme (default: %(default)s); use dark with a dark --background")
    p.add_argument("--config", type=Path,
                   help="Mermaid config JSON merged over the defaults (securityLevel stays strict)")
    p.add_argument("--width", type=int, default=1200,
                   help="browser width in px for HTML and SVG that have no size of their own "
                        "(default: %(default)s)")
    p.add_argument("--selector", default="body",
                   help="HTML only: CSS selector of the element to capture as PNG (default: whole <body>)")
    args = p.parse_args(argv)
    args.formats = [x.strip().lower() for x in args.format.split(",") if x.strip()]
    if not args.formats or any(x not in ("svg", "png") for x in args.formats):
        raise Usage("--format takes svg, png or svg,png")
    args.formats = sorted(set(args.formats))
    if args.scale <= 0 or args.scale > 10:
        raise Usage("--scale must be above 0 and at most 10")
    if args.width < 100:
        raise Usage("--width must be at least 100")
    if args.check and args.output:
        raise Usage("--check writes nothing, so -o makes no sense with it")
    return args


def kind_of(path):
    s = path.suffix.lower()
    if s in MERMAID_EXT:
        return "mermaid"
    if s in HTML_EXT:
        return "html"
    if s in SVG_EXT:
        return "svg"
    if s in MARKDOWN_EXT:
        return "markdown"
    return None


def mermaid_blocks(text):
    """(first line number, source) of each ```mermaid or ~~~mermaid fence."""
    blocks, cur, fence, start = [], None, None, 0
    for n, line in enumerate(text.splitlines(), 1):
        m = re.match(r" {0,3}(`{3,}|~{3,})\s*(\S*)", line)
        if cur is None:
            if m and m.group(2).lower() == "mermaid":
                fence, cur, start = m.group(1), [], n + 1
        elif m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) \
                and not line.strip().strip(fence[0]):
            blocks.append((start, "\n".join(cur)))
            cur = None
        else:
            cur.append(line)
    if cur is not None:
        raise Usage(f"unclosed mermaid fence at line {start - 1}")
    return blocks


def collect(inputs):
    files = []
    for item in inputs:
        if item.is_dir():
            found = sorted(p for p in item.iterdir() if p.is_file() and kind_of(p))
            if not found:
                raise Usage(f"no .mmd, .md, .html or .svg files in {item}")
            files += found
        elif item.is_file():
            if not kind_of(item):
                raise Usage(f"unsupported file type: {item} (use .mmd, .mermaid, .md, .html or .svg)")
            files.append(item)
        else:
            raise Usage(f"not found: {item}")
    return files


def destinations(src, name, kind, args, single):
    """Map each wanted format to an output path."""
    fmts = [f for f in args.formats if not (kind == "html" and f == "svg")]
    out = args.output
    paths = {}
    if out is not None and single and out.suffix.lower() in (".svg", ".png"):
        if len(args.formats) != 1:
            raise Usage("a file path for -o needs exactly one --format")
        want = out.suffix.lower()[1:]
        if want != args.formats[0]:
            raise Usage(f"-o {out} does not match --format {args.formats[0]}")
        out.parent.mkdir(parents=True, exist_ok=True)
        return {want: out} if want in fmts else {}
    for f in fmts:
        base = out if out is not None else src.parent
        base.mkdir(parents=True, exist_ok=True)
        dest = base / f"{name}.{f}"
        if dest.resolve() == src.resolve():
            raise Usage(f"output would overwrite the input: {src}; use -o")
        paths[f] = dest
    return paths


def mermaid_config(args):
    cfg = {
        "startOnLoad": False,
        "theme": args.theme,
        "fontFamily": FONT,
        # Plain SVG text instead of HTML in foreignObject, so the SVG also works in
        # viewers that are not browsers (GitHub image tags, rsvg, Inkscape).
        "htmlLabels": False,
        "flowchart": {"htmlLabels": False, "useMaxWidth": False},
        "sequence": {"useMaxWidth": False},
        "gantt": {"useMaxWidth": False},
        # Same input gives the same element ids, so the SVG is byte-stable.
        "deterministicIds": True,
        "deterministicIDSeed": "diagram-render",
    }
    if args.config:
        try:
            extra = json.loads(args.config.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise Usage(f"cannot read --config {args.config}: {e}")
        if not isinstance(extra, dict):
            raise Usage("--config must hold a JSON object")
        cfg.update(extra)
    # Never loosened, whatever the config says: diagrams are untrusted text.
    cfg["securityLevel"] = "strict"
    return cfg


def background_css(bg):
    if bg.lower() == "transparent":
        return None
    if not all(c.isalnum() or c in "#(),.% -" for c in bg):
        raise Usage(f"odd characters in --background: {bg!r}")
    return bg


def block_network(ctx, root):
    """Nothing is fetched at render time. data:, about: and blob: load; file: loads
    only below root[0] (the folder of the HTML or SVG being rendered), so an input
    cannot pull in other files from the container. Everything else is aborted."""
    def handler(route):
        url = route.request.url
        scheme = url.split(":", 1)[0]
        if scheme in ("data", "about", "blob"):
            return route.continue_()
        if scheme == "file" and root[0] is not None:
            path = Path(unquote(urlparse(url).path)).resolve()
            if path == root[0] or root[0] in path.parents:
                return route.continue_()
        return route.abort()
    ctx.route("**/*", handler)


RENDER_JS = """
async ([text, cfg]) => {
  mermaid.initialize(cfg);
  await mermaid.parse(text);
  const { svg } = await mermaid.render('diagram', text);
  return svg;
}
"""
PARSE_JS = """
async ([text, cfg]) => { mermaid.initialize(cfg); await mermaid.parse(text); return true; }
"""


def first_line(msg):
    lines = [l for l in str(msg).splitlines() if l.strip()]
    return lines[0].replace("Error: ", "", 1) if lines else "unknown error"


def warn_font(cfg):
    """Warn when the first font in the Mermaid fontFamily is not installed."""
    import subprocess
    first = str(cfg.get("fontFamily", FONT)).split(",")[0].strip().strip("\"'")
    try:
        have = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True,
                              timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return
    names = {n.strip().lower() for line in have.splitlines() for n in line.split(",")}
    generic = {"sans-serif", "serif", "monospace", "system-ui", "arial", "helvetica"}
    if first.lower() not in names and first.lower() not in generic:
        err(f"warning: font '{first}' is not installed in the image; a fallback is used, "
            "so the output differs from a machine that has it")


def mermaid_page(ctx):
    page = ctx.new_page()
    page.set_content("<!doctype html><html><body></body></html>")
    page.add_script_tag(path=str(MERMAID_JS))
    return page


def finish_svg(svg, bg):
    """Make the root element standalone: XML header, background, no inline max-width."""
    try:
        ET.fromstring(svg)
    except ET.ParseError as e:
        raise RuntimeError(f"Mermaid produced invalid SVG: {e}")
    if bg:
        svg = svg.replace("<svg ", f'<svg style="background-color: {bg};" ', 1) \
            if 'style="' not in svg.split(">", 1)[0] else \
            svg.replace('style="', f'style="background-color: {bg}; ', 1)
    if "xmlns=" not in svg.split(">", 1)[0]:
        svg = svg.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1)
    return svg + "\n"


def sized_svg(svg):
    """Copy of the SVG with width and height taken from its viewBox, so a JS-free
    page shows it at its drawn size instead of stretching it to the viewport."""
    root = ET.fromstring(svg)
    vb = [float(x) for x in root.get("viewBox", "").replace(",", " ").split()]
    if len(vb) != 4 or vb[2] <= 0 or vb[3] <= 0:
        return svg
    head, rest = svg.split(">", 1)
    for attr in ("width", "height"):
        head = re.sub(rf'\s{attr}="[^"]*"', "", head)
    return f'{head} width="{vb[2]:g}" height="{vb[3]:g}">{rest}'


def png_from_svg(ctx, svg, dest, bg):
    page = ctx.new_page()
    page.set_content(f"<!doctype html><html><body style='margin:0'>"
                     f"<div id='d' style='display:inline-block;line-height:0'>"
                     f"{sized_svg(svg)}</div></body></html>")
    page.locator("#d").screenshot(path=str(dest), omit_background=bg is None, type="png",
                                  style=f"body{{background:{bg or 'transparent'}}}")
    page.close()


def png_from_file(ctx, src, dest, bg, selector):
    """HTML or SVG file, opened with JavaScript off."""
    page = ctx.new_page()
    page.goto(src.resolve().as_uri())
    style = f"html,body{{background:{bg}}}" if bg else ""
    if kind_of(src) == "html" and selector == "body":
        style += "body{display:inline-block}"  # crop to the content, not the viewport width
    style = style or None
    target = page.locator("svg").first if kind_of(src) == "svg" else page.locator(selector).first
    target.screenshot(path=str(dest), omit_background=bg is None, type="png", style=style)
    page.close()


def check_svg(src):
    head = src.read_bytes()[:4096].lower()
    if b"<!entity" in head or b"<!doctype" in head and b"[" in head:
        raise RuntimeError("SVG with a DTD or entities is refused")
    try:
        root = ET.parse(src).getroot()
    except ET.ParseError as e:
        raise RuntimeError(f"not well-formed SVG: {e}")
    if not root.tag.endswith("}svg") and root.tag != "svg":
        raise RuntimeError(f"root element is <{root.tag}>, not <svg>")


def expand(files, args):
    """One job per diagram: a Markdown file gives one per mermaid fence, named stem-1, stem-2."""
    jobs = []
    for f in files:
        k = kind_of(f)
        if k != "markdown":
            jobs.append(dict(src=f, kind=k, name=f.stem, text=None, label=str(f), dir=f.parent))
            continue
        blocks = mermaid_blocks(f.read_text(encoding="utf-8"))
        if not blocks:
            print(f"{f}: no mermaid blocks", file=sys.stderr)
        for i, (line, text) in enumerate(blocks, 1):
            jobs.append(dict(src=f, kind="mermaid", name=f"{f.stem}-{i}", text=text,
                             label=f"{f}:{line}", dir=f.parent))
    if not jobs:
        raise Usage("nothing to render")
    return jobs


def main(argv=None):
    try:
        args = parse_args(argv)
        files = collect(args.inputs)
        bg = background_css(args.background)
        cfg = mermaid_config(args)
        if not MERMAID_JS.is_file() and any(j["kind"] == "mermaid" for j in jobs):
            raise Usage(f"Mermaid bundle missing: {MERMAID_JS}")
        jobs = expand(files, args)
        plan, seen = [], {}
        for j in jobs:
            key = (args.output or j["dir"], j["name"])
            if key in seen and not args.check:
                raise Usage(f"two inputs would write the same output name: {seen[key]} and {j['label']}")
            seen[key] = j["label"]
            plan.append(j)
        for j in plan:
            j["dests"] = {} if args.check else destinations(j["src"], j["name"], j["kind"], args, len(plan) == 1)
    except Usage as e:
        err(str(e))
        return 2
    except SystemExit as e:
        return 2 if e.code else 0

    from playwright.sync_api import sync_playwright

    failed = 0
    with sync_playwright() as pw:
        # The sandbox needs kernel features containers rarely grant. Pages are fed
        # only local content, and network access is blocked in every context.
        browser = pw.chromium.launch(args=["--no-sandbox", "--font-render-hinting=none"])

        def make_ctx(scale, js, root, width=args.width):
            ctx = browser.new_context(java_script_enabled=js, device_scale_factor=scale,
                                      viewport={"width": width, "height": 800},
                                      reduced_motion="reduce")
            block_network(ctx, root)
            return ctx

        # JavaScript is ON only here, for the page that runs the bundled Mermaid
        # and is given nothing but the diagram text. HTML and SVG inputs are
        # opened in a separate context with JavaScript OFF, as in md2pdf.
        if any(j["kind"] == "mermaid" for j in plan):
            warn_font(cfg)
        mroot = [None]  # Mermaid never needs a file: URL
        mctx = make_ctx(1, True, mroot)
        hroot = [None]
        hctx = make_ctx(args.scale, False, hroot)
        mpage = None
        for job in plan:
            src, kind, dests, label = job["src"], job["kind"], job["dests"], job["label"]
            hroot[0] = src.resolve().parent
            try:
                if kind == "mermaid":
                    if mpage is None:
                        mpage = mermaid_page(mctx)
                    text = job["text"] if job["text"] is not None else src.read_text(encoding="utf-8")
                    if not text.strip():
                        raise RuntimeError("empty file")
                    try:
                        if args.check:
                            mpage.evaluate(PARSE_JS, [text, cfg])
                            print(f"ok {label}")
                            continue
                        svg = mpage.evaluate(RENDER_JS, [text, cfg])
                    except Exception as e:
                        raise RuntimeError("Mermaid syntax error: " + first_line(
                            str(e).split("Call log")[0].replace("Page.evaluate:", "").strip()))
                    svg = finish_svg(svg, bg)
                    if "svg" in dests:
                        dests["svg"].write_text(svg, encoding="utf-8")
                    if "png" in dests:
                        png_from_svg(hctx, svg, dests["png"], bg)
                else:
                    if kind == "svg":
                        check_svg(src)
                    if args.check:
                        if kind == "html":
                            page = hctx.new_page()
                            page.goto(src.resolve().as_uri())
                            page.close()
                        print(f"ok {label}")
                        continue
                    if kind == "svg" and "svg" in dests:
                        text = src.read_text(encoding="utf-8")
                        dests["svg"].write_text(text, encoding="utf-8")
                    if "png" in dests:
                        png_from_file(hctx, src, dests["png"], bg, args.selector)
                    if kind == "html" and "svg" in args.formats and "png" not in args.formats:
                        raise RuntimeError("HTML cannot be written as SVG; use --format png")
                shown = ", ".join(str(p) for p in dests.values())
                print(f"{label} -> {shown}")
            except RuntimeError as e:
                print(f"FAIL {label}: {e}", file=sys.stderr)
                for p in dests.values():
                    p.unlink(missing_ok=True)
                failed += 1
            except Exception as e:  # browser or file problems
                print(f"FAIL {label}: {first_line(e)}", file=sys.stderr)
                for p in dests.values():
                    p.unlink(missing_ok=True)
                failed += 1
        browser.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
