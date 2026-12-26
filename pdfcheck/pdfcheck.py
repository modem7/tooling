#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""pdfcheck: check the layout of finished PDFs.

Reads each PDF with poppler (pdfinfo, pdftohtml -xml) and never writes to it.
Checks: page count, a heading alone at the foot of a page, a paragraph whose
first line is alone at the foot of a page (orphan) or whose last line is alone
at the top of the next (widow), and near-empty pages.

Exit status: 0 clean, 1 a check failed, 2 a file could not be read.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

CHECKS = ("widow", "orphan", "heading", "empty")
TIMEOUT = 120

BULLET = re.compile(r"^(?:[•◦▪‣·●○■□▶►–—*-]|\(?\d{1,3}[.)]|\(?[a-zA-Z][.)])\s")
PAGE_NO = re.compile(r"^(?:page\s+)?[-–]?\s*\d+\s*(?:(?:/|of|-)\s*\d+)?\s*[-–]?$", re.I)
MONO = re.compile(r"mono|courier|consolas|menlo|code|typewriter", re.I)
XML_BAD = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]")


class PdfError(Exception):
    pass


# ---------------------------------------------------------------- reading


def run(cmd: list[str]) -> bytes:
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=TIMEOUT)
    except FileNotFoundError:
        raise PdfError(f"{cmd[0]} not found; install poppler-utils") from None
    except subprocess.TimeoutExpired:
        raise PdfError(f"{cmd[0]} timed out after {TIMEOUT}s") from None
    if p.returncode != 0:
        msg = p.stderr.decode("utf-8", "replace").strip().splitlines()
        raise PdfError(msg[0] if msg else f"{cmd[0]} failed")
    return p.stdout


def page_count(path: str) -> int:
    out = run(["pdfinfo", path]).decode("utf-8", "replace")
    m = re.search(r"^Pages:\s+(\d+)", out, re.M)
    if not m:
        raise PdfError("could not read the page count")
    return int(m.group(1))


class Row:
    """One line of text: every text run that sits on the same baseline."""

    def __init__(self, els: list[dict]):
        els = sorted(els, key=lambda e: e["left"])
        # Inline code in a line of prose must not make it look like code.
        main = max([e for e in els if not e["mono"]] or els, key=lambda e: len(e["text"]))
        self.top = min(e["top"] for e in els)
        self.bottom = max(e["top"] + e["height"] for e in els)
        self.left = els[0]["left"]
        self.right = max(e["left"] + e["width"] for e in els)
        self.size = main["size"]
        self.mono = all(e["mono"] for e in els)
        self.bold = all(e["bold"] for e in els)
        self.text = " ".join(e["text"] for e in els)
        self.height = self.bottom - self.top
        # Runs far apart on one line are table cells or columns, not prose.
        self.lefts = [e["left"] for e in els]
        self.wide = any(b["left"] - (a["left"] + a["width"]) > 1.5 * self.size
                        for a, b in zip(els, els[1:]))


class Para:
    def __init__(self, rows: list[Row]):
        self.rows = rows
        self.top = rows[0].top
        self.bottom = rows[-1].bottom
        self.table = any(r.wide for r in rows)
        self.text = " ".join(r.text for r in rows)

    @property
    def single(self) -> bool:
        return len(self.rows) == 1


def read_pages(path: str, n: int) -> list[dict]:
    raw = run(["pdftohtml", "-xml", "-i", "-q", "-nomerge", "-zoom", "1", "-stdout", path])
    try:
        root = ET.fromstring(XML_BAD.sub(b" ", raw))
    except ET.ParseError as e:
        raise PdfError(f"could not read the text layout ({e})") from None
    # A font is declared once, on the first page that uses it.
    fonts = {f.get("id"): (float(f.get("size", 0)), bool(MONO.search(f.get("family", ""))))
             for f in root.iter("fontspec")}
    pages = []
    for page in root.iter("page"):
        els = []
        for t in page.iter("text"):
            text = re.sub(r"\s+", " ", "".join(t.itertext())).strip()
            if not text:
                continue
            kids = [k for k in t if k.tag == "b"]
            bold = bool(kids) and not (t.text or "").strip() and all(not (k.tail or "").strip() for k in t)
            size, mono = fonts.get(t.get("font"), (0.0, False))
            els.append({"top": float(t.get("top")), "left": float(t.get("left")),
                        "width": float(t.get("width")), "height": float(t.get("height")),
                        "size": size, "mono": mono, "bold": bold, "text": text})
        pages.append({"width": float(page.get("width")), "height": float(page.get("height")), "els": els})
    if len(pages) != n:
        raise PdfError(f"pdfinfo reports {n} pages but the layout has {len(pages)}")
    return pages


# ---------------------------------------------------------------- layout


def to_rows(els: list[dict]) -> list[Row]:
    rows: list[list[dict]] = []
    bounds: list[tuple[float, float]] = []
    for e in sorted(els, key=lambda e: (e["top"], e["left"])):
        c = e["top"] + e["height"] / 2
        if rows and bounds[-1][0] - 2 <= c <= bounds[-1][1] + 2:
            rows[-1].append(e)
            bounds[-1] = (min(bounds[-1][0], e["top"]), max(bounds[-1][1], e["top"] + e["height"]))
        else:
            rows.append([e])
            bounds.append((e["top"], e["top"] + e["height"]))
    return [Row(r) for r in rows]


def mark_cells(rows: list[Row]) -> None:
    """A line that starts where a table column starts on this page is a cell, not prose."""
    cols = [x for r in rows if r.wide for x in r.lefts[1:]]
    for r in rows:
        if not r.wide and any(abs(r.left - x) <= 3 for x in cols):
            r.wide = True


def furniture(pages_rows: list[list[Row]], heights: list[float]) -> list[list[Row]]:
    """Drop running headers, footers and page numbers: they are not content."""
    def norm(r: Row) -> str:
        return re.sub(r"\d+", "#", r.text.lower())

    def margin(r: Row, h: float) -> bool:
        return r.bottom < 0.12 * h or r.top > 0.88 * h

    seen: dict[str, list[tuple[int, float]]] = {}
    for i, rows in enumerate(pages_rows):
        for r in rows:
            if margin(r, heights[i]):
                seen.setdefault(norm(r), []).append((i, r.top))

    def is_furniture(i: int, r: Row) -> bool:
        if not margin(r, heights[i]):
            return False
        if PAGE_NO.match(r.text):
            return True
        return any(j != i and abs(t - r.top) <= 3 for j, t in seen.get(norm(r), []))

    return [[r for r in rows if not is_furniture(i, r)] for i, rows in enumerate(pages_rows)]


def to_paras(rows: list[Row]) -> list[Para]:
    out: list[list[Row]] = []
    for r in rows:
        if out:
            p = out[-1][-1]
            same = (not r.wide and not p.wide and r.top - p.top <= 1.75 * max(r.size, p.size)
                    and abs(r.size - p.size) < 2 and r.bold == p.bold
                    and not BULLET.match(r.text) and abs(r.left - p.left) <= 6 * r.size)
            if same:
                out[-1].append(r)
                continue
        out.append([r])
    return [Para(rs) for rs in out]


class Doc:
    """Page layout plus the measures shared by the checks."""

    def __init__(self, pages: list[dict]):
        rows = [to_rows(p["els"]) for p in pages]
        for rs in rows:
            mark_cells(rs)
        self.height = [p["height"] for p in pages]
        self.rows = furniture(rows, self.height)
        self.paras = [to_paras(r) for r in self.rows]
        allrows = [r for rs in self.rows for r in rs if not r.wide]
        # Monospace text is code when the document also has proportional text: it
        # must not set the body size, and it is never a heading.
        self.code = any(not r.mono for r in allrows)
        sizes = Counter()
        for r in allrows:
            if not (self.code and r.mono):
                sizes[r.size] += len(r.text)
        self.body = sizes.most_common(1)[0][0] if sizes else 0.0
        # Wrapped lines run to the right margin; measure it from the lines that wrap.
        wrapped = [r for ps in self.paras for p in ps if not p.table for r in p.rows[:-1]
                   if abs(r.size - self.body) < 1 and not (self.code and r.mono)]
        self.text_right = None
        self.text_left = None
        if len(wrapped) >= 3:
            rights = sorted(r.right for r in wrapped)
            self.text_right = rights[int(0.9 * (len(rights) - 1))]
            self.text_left = statistics.median(r.left for r in wrapped)

    def heading(self, p: Para) -> bool:
        if p.table or len(p.rows) > 2 or len(p.text.split()) > 16:
            return False
        r = p.rows[0]
        if self.code and r.mono:
            return False
        ends = re.sub(r"[\"')\]”’]+$", "", p.text)[-1:]
        letters = [c for c in p.text if c.isalpha()]
        if self.body and r.size >= self.body + 1 and ends != ".":
            return True
        if r.bold and ends not in ".!?,;" and len(p.text.split()) <= 12:
            return True
        return len(letters) >= 3 and all(c.isupper() for c in letters) and ends != "."

    def continues(self, tail: Para, head: Para) -> bool:
        """Does the first line of `head` carry on the paragraph that ends `tail`?"""
        if tail.table or head.table or self.heading(head):
            return False
        t, h = tail.rows[-1], head.rows[0]
        if BULLET.match(h.text) or abs(h.size - t.size) >= 1 or h.bold != t.bold:
            return False
        if self.code and h.mono != t.mono:
            return False
        first = next((c for c in h.text if c.isalpha()), "")
        if first.islower():
            return True
        if re.sub(r"[\"')\]”’]+$", "", t.text)[-1:] not in ".!?…:":
            return True
        if self.text_right is not None:
            width = self.text_right - self.text_left
            return t.right >= self.text_left + 0.9 * width
        return False


# ---------------------------------------------------------------- checks


def quote(text: str, n: int = 60) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def check_file(path: str, args: argparse.Namespace) -> dict:
    res: dict = {"file": path, "pages": None, "ok": True, "findings": [], "error": None}

    def add(check: str, page: int, message: str, text: str | None = None) -> None:
        f = {"check": check, "page": page, "message": message}
        if text is not None:
            f["text"] = text
        res["findings"].append(f)

    try:
        if not Path(path).is_file():
            raise PdfError("no such file")
        real = str(Path(path).resolve())
        n = page_count(real)
        res["pages"] = n
        if args.max_pages is not None and n > args.max_pages:
            add("max-pages", n, f"{n} pages, over the limit of {args.max_pages}")
        if args.min_pages is not None and n < args.min_pages:
            add("min-pages", n, f"{n} pages, under the minimum of {args.min_pages}")
        doc = Doc(read_pages(real, n))
    except PdfError as e:
        res["error"] = str(e)
        res["ok"] = False
        return res

    skip = set(args.skip or [])
    if "empty" not in skip:
        for i, rows in enumerate(doc.rows):
            if not rows:
                add("empty", i + 1, f"page {i + 1} has no text (blank or image-only)")
                continue
            used = (max(r.bottom for r in rows) - min(r.top for r in rows)) / doc.height[i]
            if used < args.min_fill:
                add("empty", i + 1, f"page {i + 1} is nearly empty: {len(rows)} line(s) over "
                    f"{used:.0%} of the page height", quote(" ".join(r.text for r in rows)))

    for i in range(n - 1):
        if not doc.paras[i] or not doc.paras[i + 1]:
            continue
        tail, head = doc.paras[i][-1], doc.paras[i + 1][0]
        if "heading" not in skip and doc.heading(tail):
            add("heading", i + 1, f"heading alone at the foot of page {i + 1}, "
                f"its text starts page {i + 2}", quote(tail.text))
        elif doc.continues(tail, head):
            if "orphan" not in skip and tail.single:
                add("orphan", i + 1, f"one line of a paragraph alone at the foot of page {i + 1}, "
                    f"the rest on page {i + 2}", quote(tail.text))
            elif "widow" not in skip and head.single and not tail.single:
                add("widow", i + 2, f"last line of a paragraph alone at the top of page {i + 2}, "
                    f"the rest on page {i + 1}", quote(head.text))

    res["ok"] = not res["findings"]
    return res


def render(res: dict) -> str:
    if res["error"]:
        return f"{res['file']}: ERROR {res['error']}"
    n = res["pages"]
    unit = "page" if n == 1 else "pages"
    if res["ok"]:
        return f"{res['file']}: ok ({n} {unit})"
    lines = [f"{res['file']}: FAIL ({n} {unit})"]
    for f in res["findings"]:
        extra = f': "{f["text"]}"' if "text" in f else ""
        lines.append(f"  [{f['check']}] {f['message']}{extra}")
    return "\n".join(lines)


def fraction(s: str) -> float:
    v = float(s)
    if not 0 <= v <= 1:
        raise argparse.ArgumentTypeError("must be between 0 and 1")
    return v


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="pdfcheck",
        description="Check the layout of finished PDFs. Read-only. "
                    "Exit 0 when clean, 1 when a check fails, 2 when a file cannot be read.")
    ap.add_argument("files", nargs="+", metavar="FILE.pdf")
    ap.add_argument("--max-pages", type=int, metavar="N", help="fail when a PDF has more than N pages")
    ap.add_argument("--min-pages", type=int, metavar="N", help="fail when a PDF has fewer than N pages")
    ap.add_argument("--min-fill", type=fraction, default=0.08, metavar="F",
                    help="a page whose text spans less than this fraction of its height is nearly "
                         "empty (default 0.08)")
    ap.add_argument("--skip", action="append", choices=CHECKS, metavar="CHECK",
                    help=f"turn a check off; repeatable ({', '.join(CHECKS)})")
    ap.add_argument("--json", action="store_true", help="print one JSON document instead of the report")
    args = ap.parse_args(argv)

    results = [check_file(f, args) for f in args.files]
    failed = any(r["findings"] for r in results)
    errored = any(r["error"] for r in results)
    if args.json:
        print(json.dumps({"ok": not (failed or errored), "files": results}, indent=2, ensure_ascii=False))
    else:
        print("\n".join(render(r) for r in results))
    return 2 if errored else 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
