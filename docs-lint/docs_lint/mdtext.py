# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Small Markdown helpers: fences, code spans, headings and anchors.

Ported from the cheat-sheets link checker. Not a full Markdown parser; it
covers ATX headings, inline and reference links, fenced code and inline code.
"""

import re
from urllib.parse import unquote

FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
HEADING_RE = re.compile(r"^\s{0,3}#{1,6}(\s|$)")
ATX_RE = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+(.*?))?[ \t]*$")
CLOSING_HASHES_RE = re.compile(r"(?:^|[ \t]+)#+$")
# Link text allows one level of nested brackets, e.g. [![img](a)](b).
LINK_RE = re.compile(
    r"!?\[(?:[^\[\]]|\[[^\[\]]*\])*\]"
    r"\(\s*(<[^>\n]*>|[^)\s]+)(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?\s*\)"
)
REF_DEF_RE = re.compile(r"^ {0,3}\[[^\]]+\]:\s*(<[^>\n]*>|\S+)")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
BACKTICKS_RE = re.compile(r"`+")
CODE_SPAN_RE = re.compile(r"(`+)(.+?)(?<!`)\1(?!`)")
INLINE_LINK_RE = re.compile(r"!?\[([^\[\]]*)\]\([^)]*\)")
HTML_TAG_RE = re.compile(r"<[^>]+>")
EMPH_UNDERSCORE_RE = re.compile(r"(?<![^\W_])_+|_+(?![^\W_])")
SLUG_STRIP_RE = re.compile(r"[^\w\- ]")


def strip_inline_code(line):
    """Blank out inline code spans (matching backtick runs) in a line."""
    out, pos = [], 0
    while True:
        m = BACKTICKS_RE.search(line, pos)
        if not m:
            out.append(line[pos:])
            break
        run = m.group(0)
        end = re.compile(r"(?<!`)" + re.escape(run) + r"(?!`)").search(line, m.end())
        if not end:
            out.append(line[pos:m.end()])
            pos = m.end()
            continue
        out.append(line[pos:m.start()])
        out.append(" " * (end.end() - m.start()))
        pos = end.end()
    return "".join(out)


def unfenced_lines(lines):
    """Yield (line_number, text) for raw lines outside fenced code blocks."""
    fence = None
    for num, line in enumerate(lines, 1):
        m = FENCE_RE.match(line)
        if fence is None:
            if m:
                marker, info = m.group(1), m.group(2)
                if not (marker[0] == "`" and "`" in info):
                    fence = marker
                    continue
            yield num, line
        elif (
            m
            and m.group(1)[0] == fence[0]
            and len(m.group(1)) >= len(fence)
            and not m.group(2).strip()
        ):
            fence = None


def prose_lines(lines):
    """Yield (line_number, text) outside fences with code spans blanked."""
    for num, line in unfenced_lines(lines):
        yield num, strip_inline_code(line)


def _strip_markup(text):
    prev = None
    while prev != text:
        prev = text
        text = INLINE_LINK_RE.sub(r"\1", text)
    text = HTML_TAG_RE.sub("", text).replace("*", "")
    return EMPH_UNDERSCORE_RE.sub("", text)


def heading_text(text):
    parts, pos = [], 0
    for m in CODE_SPAN_RE.finditer(text):
        parts.append(_strip_markup(text[pos:m.start()]))
        parts.append(m.group(2).strip())
        pos = m.end()
    parts.append(_strip_markup(text[pos:]))
    return "".join(parts)


def slugify(text):
    """GitHub-style anchor slug for heading text."""
    return SLUG_STRIP_RE.sub("", heading_text(text).strip().lower()).replace(" ", "-")


def heading_anchors(text):
    """Set of anchors for ATX headings outside fences (github-slugger scheme)."""
    anchors, counts = set(), {}
    for _, line in unfenced_lines(text.splitlines()):
        m = ATX_RE.match(line)
        if not m:
            continue
        base = slugify(CLOSING_HASHES_RE.sub("", m.group(1) or ""))
        slug = base
        while slug in counts:
            counts[base] += 1
            slug = "{}-{}".format(base, counts[base])
        counts[slug] = 0
        anchors.add(slug)
    return anchors


def link_target(raw):
    """Return (path, fragment) for a link target, or None if not checked.

    path is "" for a same-file link such as #heading. External URLs and
    root-relative paths are not checked.
    """
    if raw.startswith("<") and raw.endswith(">"):
        raw = raw[1:-1]
    raw = raw.strip()
    if not raw or raw.startswith("/") or SCHEME_RE.match(raw):
        return None
    fragment = None
    if "#" in raw:
        raw, fragment = raw.split("#", 1)
    path = unquote(raw.split("?", 1)[0])
    if not path and fragment is None:
        return None
    return path, fragment
