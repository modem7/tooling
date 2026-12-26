#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Write fictional test PDFs for pdfcheck, with no dependencies.

Usage: fixtures.py OUTDIR

Text is Courier, so every glyph has the same width and the lines wrap the same
way on every machine. Each page is a list of blocks:
  ("h", text)        heading, bold 16pt
  ("p", [lines])     paragraph, 11pt, one string per line
  ("pp", [lines])    proportional (Helvetica) paragraph, 11pt
  ("code", [lines])  code, Courier 9pt, tightly spaced
  ("to", y)          move down to y points from the top, to put the next block at the foot
"""
import sys
import textwrap
from pathlib import Path

W, H, MARGIN = 595, 842, 56
BODY, LEAD, HEAD, HLEAD, GAP = 11, 15, 16, 22, 9

WORDS = ("the quick report covers every service in the fictional estate and lists what changed "
         "during the quarter, who signed it off, and what remains open for the next review").split()


def lines(n, start=0, end="."):
    """n wrapped lines of invented prose; the last line is short and ends with `end`."""
    text, i = "", start
    out = []
    while len(out) < n:
        text = ""
        while len(text) < 64:
            text += (" " if text else "") + WORDS[i % len(WORDS)]
            i += 1
        out.append(text)
    out[-1] = out[-1][:30].rstrip(", ") + end
    out[0] = out[0][0].upper() + out[0][1:]
    return out


def esc(s):
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def page_stream(blocks, no, total):
    ops, y = [], MARGIN + HEAD
    for kind, val in blocks:
        if kind == "to":
            y = val
        elif kind == "h":
            ops.append(f"BT /F2 {HEAD} Tf {MARGIN} {H - y} Td ({esc(val)}) Tj ET")
            y += HLEAD + GAP
        elif kind == "pp":
            for ln in val:
                ops.append(f"BT /F3 {BODY} Tf {MARGIN} {H - y} Td ({esc(ln)}) Tj ET")
                y += LEAD
            y += GAP
        elif kind == "code":
            for ln in val:
                ops.append(f"BT /F1 9 Tf {MARGIN} {H - y} Td ({esc(ln)}) Tj ET")
                y += 11
            y += GAP
        else:
            for ln in val:
                ops.append(f"BT /F1 {BODY} Tf {MARGIN} {H - y} Td ({esc(ln)}) Tj ET")
                y += LEAD
            y += GAP
    foot = f"{no} / {total}"
    ops.append(f"BT /F1 9 Tf {W // 2 - 15} 30 Td ({foot}) Tj ET")
    return "\n".join(ops).encode("latin-1")


def write_pdf(path, pages):
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for i, blocks in enumerate(pages, 1):
        data = page_stream(blocks, i, len(pages))
        objs.append(f"<< /Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream")
        content = len(objs)
        objs.append((f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W} {H}] /Contents {content} 0 R "
                     "/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> >>").encode())
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode()
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for o in offs:
        out += f"{o:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    Path(path).write_bytes(out)


def full_page(seed):
    """A page of whole paragraphs that ends cleanly."""
    return [("h", f"Section {seed}"), ("p", lines(6, seed)), ("p", lines(5, seed + 3)),
            ("p", lines(7, seed + 5)), ("p", lines(4, seed + 7))]


def build(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    # Clean: a paragraph splits across the break with several lines on each side.
    write_pdf(out / "good.pdf", [
        full_page(1) + [("p", lines(5, 2, end=","))],
        [("p", lines(4, 9)), ("h", "Section 2"), ("p", lines(6, 4)), ("p", lines(5, 6))],
    ])
    # Four clean pages, for --max-pages.
    write_pdf(out / "long.pdf", [full_page(i) for i in range(1, 5)])
    # A heading is the last thing on page 1.
    write_pdf(out / "stranded-heading.pdf", [
        full_page(1) + [("to", 770), ("h", "Section 2")],
        [("p", lines(6, 4)), ("p", lines(5, 6))],
    ])
    # One line of a paragraph at the foot of page 1; the other three open page 2.
    write_pdf(out / "orphan.pdf", [
        full_page(1) + [("to", 770), ("p", lines(1, 2, end=","))],
        [("p", lines(3, 6)), ("p", lines(5, 8))],
    ])
    # Three lines at the foot of page 1; the paragraph's last line opens page 2.
    write_pdf(out / "widow.pdf", [
        full_page(1) + [("to", 740), ("p", lines(3, 2, end=","))],
        [("p", ["and what remains open."]), ("p", lines(5, 8)), ("p", lines(5, 3))],
    ])
    # Mostly code, with prose a point larger than the code. A two-line paragraph
    # ends page 1 and a code block opens page 2; none of that is a heading.
    code = [f"    curl -s https://example.test/v1/items/{i} -H 'accept: json'" for i in range(60)]
    write_pdf(out / "code-after-prose.pdf", [
        [("pp", ["Items are listed below, one request each."]), ("code", code[:40]),
         ("to", 770), ("pp", ["Required headers are listed in the next block,", "and every request needs both of them."])],
        [("code", code[40:]), ("pp", ["That is every request the sheet needs."])],
    ])
    # A single line spills onto a second page.
    write_pdf(out / "sparse.pdf", [full_page(1), [("p", lines(1, 3))]])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: fixtures.py OUTDIR")
    build(sys.argv[1])
