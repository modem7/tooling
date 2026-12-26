# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Checks `links` (relative links and anchors) and `empty` (empty files)."""

import os
import re
from urllib.parse import unquote

from .core import Context, Finding, check
from .mdtext import (HEADING_RE, LINK_RE, REF_DEF_RE, heading_anchors,
                     link_target, prose_lines)


@check("links", "relative links and #anchors resolve")
def check_links(ctx: Context):
    cache = {}

    def anchors_for(path):
        key = os.path.realpath(path)
        if key not in cache:
            cache[key] = heading_anchors(ctx.read(key))
        return cache[key]

    for path in ctx.files:
        name = ctx.rel(path)
        base = os.path.dirname(path)
        for num, line in prose_lines(ctx.read(path).splitlines()):
            raws = [m.group(1) for m in LINK_RE.finditer(line)]
            ref = REF_DEF_RE.match(line)
            if ref:
                raws.append(ref.group(1))
            for raw in raws:
                parsed = link_target(raw)
                if parsed is None:
                    continue
                target, fragment = parsed
                full = os.path.join(base, target) if target else path
                if not os.path.exists(full):
                    yield Finding(name, num, "links", "broken link: " + raw)
                elif (fragment and os.path.isfile(full) and full.lower().endswith(".md")
                      and unquote(fragment).lower() not in anchors_for(full)):
                    yield Finding(name, num, "links", "broken anchor: " + raw)


@check("empty", "no empty files, or files holding only a title")
def check_empty(ctx: Context):
    for path in ctx.files:
        content = [ln for ln in ctx.read(path).splitlines() if ln.strip()]
        if not content:
            yield Finding(ctx.rel(path), 1, "empty", "file is empty")
        elif len(content) == 1 and HEADING_RE.match(content[0]):
            yield Finding(ctx.rel(path), 1, "empty", "file has only a title and no content")


# A [[ not followed by ':' so POSIX classes like [[:alpha:]] pass.
WIKILINK_RE = re.compile(r"\[\[(?!:)([^\[\]\n]*)\]\]")


@check("wikilinks", "[[wikilinks]] are not allowed; use relative Markdown links", default=False)
def check_wikilinks(ctx: Context):
    for path in ctx.files:
        for num, line in prose_lines(ctx.read(path).splitlines()):
            for m in WIKILINK_RE.finditer(line):
                yield Finding(ctx.rel(path), num, "wikilinks",
                              "wikilink [[{}]] not allowed, use a relative Markdown link".format(m.group(1)))
