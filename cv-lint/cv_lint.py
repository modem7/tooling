#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""cv-lint: writing checks for CVs, cover letters and other prose Markdown.

Read-only. Checks Markdown files line by line, and cv-template style
`cv.yaml` files by their bullet structure. See README.md.
"""
import argparse
import json
import re
import sys
import tomllib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import yaml

VERSION = "0.1.0"

# id -> (severity, default for Markdown, default for YAML, description)
CHECKS = {
    "dash": ("warning", True, True, "em dashes, spaced or stray en dashes and ' -- ' used as punctuation"),
    "full-stops": ("warning", True, True, "bullets that end with a full stop when most do not, or the reverse"),
    "empty-bullet": ("error", True, True, "bullets with no text"),
    "untagged-bullet": ("warning", False, True, "bullets with no tags (YAML: tags list; Markdown: <!-- tags: a, b -->)"),
    "double-space": ("warning", True, True, "two or more spaces between words"),
    "repeated-word": ("warning", True, True, "the same word twice in a row"),
    "trailing-whitespace": ("warning", True, True, "spaces or tabs at the end of a line"),
    "placeholder": ("error", True, True, "unfilled {{placeholder}} text"),
}
DEFAULT_ALLOW_REPEATS = {"had", "that"}

BULLET = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(\S.*)$")
EMPTY_BULLET = re.compile(r"^(\s*)([-*+]|\d+[.)])\s*$")
HRULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
HEADING = re.compile(r"^\s{0,3}#{1,6}(\s|$)")
FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
TAGS_COMMENT = re.compile(r"<!--\s*tags?:\s*(.*?)\s*-->")
CODE_SPAN = re.compile(r"(`+).+?\1")
LINK_URL = re.compile(r"\]\([^)\s]*[^)]*\)")
BARE_URL = re.compile(r"(?:https?://|mailto:|<https?://)[^\s>)]+")
HTML_COMMENT = re.compile(r"<!--.*?-->")
PLACEHOLDER = re.compile(r"\{\{.*?\}\}")
REPEAT = re.compile(r"(?<![\w'])([A-Za-z][A-Za-z']*)(\s+)\1(?![\w'])", re.I)
EN_OK_AFTER = re.compile(r"\s*(present|now|current|today|date)\b", re.I)


@dataclass
class Finding:
    file: str
    line: int
    check: str
    message: str

    @property
    def severity(self):
        return CHECKS[self.check][0]


def mask(text):
    """Blank out code, URLs and comments so text checks ignore them."""
    for rx in (CODE_SPAN, LINK_URL, BARE_URL, HTML_COMMENT):
        text = rx.sub(lambda m: "\0" * len(m.group(0)), text)
    return text


# ---------------------------------------------------------------- text checks

def check_text(text, line, file, enabled, allow, out):
    """Checks that apply to one line of prose (already masked)."""
    if "dash" in enabled:
        for i, ch in enumerate(text):
            if ch == "—":
                out.append(Finding(file, line, "dash", "em dash; use a comma, colon, brackets or a new sentence"))
            elif ch == "–":
                before = text[:i].rstrip()
                after = text[i + 1:].lstrip()
                spaced = i > 0 and text[i - 1].isspace() or text[i + 1:i + 2].isspace()
                if not spaced and before and after and before[-1].isalnum() and after[0].isalnum():
                    continue  # 2019-2022, Smith-Jones
                if before[-1:].isdigit() and (after[:1].isdigit() or EN_OK_AFTER.match(text[i + 1:])):
                    continue  # spaced date range such as 2019 - 2022 or 2019 - Present
                out.append(Finding(file, line, "dash", "en dash used as punctuation; use a comma or a hyphen"))
        if " -- " in text:
            out.append(Finding(file, line, "dash", "' -- ' used as a dash; use a comma, colon or a new sentence"))
    if "double-space" in enabled and re.search(r"\S {2,}\S", text.strip()):
        out.append(Finding(file, line, "double-space", "double space between words"))
    if "repeated-word" in enabled:
        for m in REPEAT.finditer(text):
            if m.group(1).lower() not in allow:
                out.append(Finding(file, line, "repeated-word", f"repeated word '{m.group(1)}'"))


def check_placeholder(raw, line, file, out):
    for m in PLACEHOLDER.finditer(raw):
        out.append(Finding(file, line, "placeholder", f"unfilled placeholder {m.group(0)[:40]}"))


def check_trailing(lines, file, out, code_lines=frozenset()):
    for n, raw in enumerate(lines, 1):
        if raw != raw.rstrip(" \t"):
            nxt = lines[n].strip() if n < len(lines) else ""
            hard_break = raw.endswith("  ") and not raw.endswith("   ") and raw.strip() and nxt \
                and n not in code_lines and not file.endswith((".yaml", ".yml"))
            if not hard_break:
                out.append(Finding(file, n, "trailing-whitespace", "trailing whitespace"))


def stop_findings(items, file, out):
    """items: [(line, ends_with_stop)]. Flag the minority style."""
    if len(items) < 2 or len({s for _, s in items}) < 2:
        return
    majority = Counter(s for _, s in items).most_common()
    if majority[0][1] == majority[1][1]:
        style = items[0][1]  # tie: the first bullet sets the style
    else:
        style = majority[0][0]
    for line, stop in items:
        if stop != style:
            out.append(Finding(file, line, "full-stops",
                               f"{'ends with' if stop else 'lacks'} a full stop, unlike most bullets"))


def ends_with_stop(text):
    return text.rstrip().rstrip("*_\"'").endswith(".")


# ------------------------------------------------------------------- Markdown

def lint_markdown(path, src, enabled, allow, stops_scope):
    out = []
    file = str(path)
    lines = src.split("\n")
    if lines and lines[-1] == "":
        lines.pop()

    # Pass 1: which lines are prose, which are code or front matter.
    prose = {}
    code_lines = set()
    fence = None
    front = bool(lines) and lines[0].strip() == "---"
    for n, raw in enumerate(lines, 1):
        if front:
            code_lines.add(n)
            if n > 1 and raw.strip() in ("---", "..."):
                front = False
            continue
        m = FENCE.match(raw)
        if fence:
            code_lines.add(n)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
            continue
        if m:
            fence = m.group(1)
            code_lines.add(n)
            continue
        prose[n] = raw

    if "trailing-whitespace" in enabled:
        check_trailing(lines, file, out, code_lines)

    # Pass 2: text checks and bullet collection.
    groups = {}      # indent -> [item]
    all_items = []
    all_lists = []   # every list seen, as a list of items
    last = None      # item the current line may continue
    blank_before = False
    for n in range(1, len(lines) + 1):
        if n not in prose:
            groups.clear()
            last = None
            continue
        raw = prose[n]
        if "placeholder" in enabled:
            check_placeholder(mask_code_only(raw), n, file, out)
        text = mask(raw)
        check_text(re.sub(r"^\s*([-*+]|\d+[.)])\s+", lambda m: " " * len(m.group(0)), text), n, file, enabled, allow, out)

        if not raw.strip():
            blank_before = True
            continue
        was_blank, blank_before = blank_before, False
        if HRULE.match(raw):
            groups.clear()
            last = None
            continue
        if EMPTY_BULLET.match(raw):
            if "empty-bullet" in enabled:
                out.append(Finding(file, n, "empty-bullet", "empty bullet"))
            continue
        m = BULLET.match(raw.expandtabs(4))
        if m:
            indent = len(m.group(1))
            for k in [k for k in groups if k > indent]:
                del groups[k]
            body = m.group(3)
            tags = TAGS_COMMENT.search(body)
            body_text = TAGS_COMMENT.sub("", body).strip()
            if not body_text:
                if "empty-bullet" in enabled:
                    out.append(Finding(file, n, "empty-bullet", "empty bullet"))
                last = None
                continue
            item = {"line": n, "indent": indent, "text": body_text,
                    "tagged": bool(tags and [t for t in tags.group(1).split(",") if t.strip()])}
            if indent not in groups:
                groups[indent] = []
                all_lists.append(groups[indent])
            groups[indent].append(item)
            all_items.append(item)
            last = item
            continue
        # not a bullet: continuation of the last bullet, or the end of the list
        indent = len(raw) - len(raw.lstrip())
        is_block = HEADING.match(raw) or raw.lstrip().startswith(("|", ">"))
        if last and not is_block and (indent > last["indent"] or not was_blank):
            last["text"] = (last["text"] + " " + TAGS_COMMENT.sub("", raw).strip()).strip()
            if TAGS_COMMENT.search(raw):
                last["tagged"] = True
            continue
        groups.clear()
        last = None

    if "untagged-bullet" in enabled:
        for it in all_items:
            if not it["tagged"]:
                out.append(Finding(file, it["line"], "untagged-bullet",
                                   "bullet has no <!-- tags: ... --> comment"))
    if "full-stops" in enabled:
        def usable(items):
            return [(i["line"], ends_with_stop(i["text"])) for i in items if not i["text"].rstrip().endswith(":")]
        if stops_scope == "file":
            stop_findings(usable(all_items), file, out)
        else:
            for items in all_lists:
                stop_findings(usable(items), file, out)
    return out


def mask_code_only(raw):
    return CODE_SPAN.sub(lambda m: "\0" * len(m.group(0)), raw)


# ----------------------------------------------------------------------- YAML

def lint_yaml(path, src, enabled, allow):
    out = []
    file = str(path)
    lines = src.split("\n")
    if "trailing-whitespace" in enabled:
        check_trailing(lines, file, out)
    try:
        root = yaml.compose(src)
    except yaml.YAMLError as e:
        raise SystemExit(f"cv-lint: {file}: not valid YAML: {str(e).splitlines()[0]}") from None
    if root is None:
        return out

    def scalars(node):
        if isinstance(node, yaml.ScalarNode):
            yield node
        elif isinstance(node, yaml.SequenceNode):
            for c in node.value:
                yield from scalars(c)
        elif isinstance(node, yaml.MappingNode):
            for _, v in node.value:  # values only, keys are field names
                yield from scalars(v)

    for node in scalars(root):
        if not isinstance(node.value, str) or not node.value.strip():
            continue
        line = node.start_mark.line + 1
        if "placeholder" in enabled:
            check_placeholder(node.value, line, file, out)
        for part in node.value.split("\n"):
            check_text(mask(part), line, file, enabled, allow, out)

    def get(mapping, key):
        for k, v in mapping.value:
            if isinstance(k, yaml.ScalarNode) and k.value == key:
                return v
        return None

    bullets = []   # (line, text)
    stop_texts = []

    def visit(node, parent_key=None):
        if isinstance(node, yaml.MappingNode):
            for k, v in node.value:
                visit(v, k.value if isinstance(k, yaml.ScalarNode) else None)
        elif isinstance(node, yaml.SequenceNode):
            for c in node.value:
                if parent_key == "bullets":
                    bullets.append(c)
                elif parent_key == "projects" and isinstance(c, yaml.MappingNode):
                    t = get(c, "text")
                    if isinstance(t, yaml.ScalarNode) and t.value.strip():
                        stop_texts.append((t.start_mark.line + 1, ends_with_stop(t.value)))
                visit(c, parent_key)

    visit(root)
    for b in bullets:
        line = b.start_mark.line + 1
        if isinstance(b, yaml.MappingNode):
            text = get(b, "text")
            tags = get(b, "tags")
            if not isinstance(text, yaml.ScalarNode) or not text.value.strip():
                if "empty-bullet" in enabled:
                    out.append(Finding(file, line, "empty-bullet", "bullet needs a text key"))
                continue
            line = text.start_mark.line + 1
            stop_texts.append((line, ends_with_stop(text.value)))
            if "untagged-bullet" in enabled and (tags is None or not getattr(tags, "value", None)
                                                  or (isinstance(tags, yaml.ScalarNode) and not tags.value.strip())):
                out.append(Finding(file, line, "untagged-bullet", "bullet has no tags"))
        elif isinstance(b, yaml.ScalarNode):
            if not b.value.strip():
                if "empty-bullet" in enabled:
                    out.append(Finding(file, line, "empty-bullet", "empty bullet"))
                continue
            stop_texts.append((line, ends_with_stop(b.value)))
            if "untagged-bullet" in enabled:
                out.append(Finding(file, line, "untagged-bullet", "bullet has no tags (use text and tags keys)"))
    if "full-stops" in enabled:
        stop_findings(sorted(stop_texts), file, out)
    return out


# ------------------------------------------------------------------------ CLI

def split_ids(value):
    ids = [x.strip() for x in value.split(",") if x.strip()]
    bad = [x for x in ids if x not in CHECKS]
    if bad:
        raise SystemExit(f"cv-lint: unknown check(s): {', '.join(bad)} (see --list-checks)")
    return ids


def load_config(path, explicit):
    if path is None:
        return {}
    p = Path(path)
    if not p.is_file():
        if explicit:
            raise SystemExit(f"cv-lint: config file not found: {p}")
        return {}
    try:
        cfg = tomllib.loads(p.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError) as e:
        raise SystemExit(f"cv-lint: {p}: {e}") from None
    known = {"select", "ignore", "strict", "allow-repeats", "stops-scope"}
    extra = set(cfg) - known
    if extra:
        raise SystemExit(f"cv-lint: {p}: unknown key(s): {', '.join(sorted(extra))}")
    return cfg


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="cv-lint",
        description="Writing checks for CVs, cover letters and other prose Markdown (and cv.yaml). "
                    "Exit 0 when clean, 1 when a check fails, 2 on a usage or read error.")
    ap.add_argument("files", nargs="*", metavar="FILE", help="Markdown (.md) or cv-template YAML (.yaml, .yml) files")
    ap.add_argument("--select", metavar="IDS", help="run only these checks (comma separated)")
    ap.add_argument("--ignore", metavar="IDS", help="skip these checks (comma separated)")
    ap.add_argument("--strict", action="store_true", default=None, help="treat warnings as errors")
    ap.add_argument("--stops-scope", choices=["list", "file"], help="compare full stops within each list (default) or across the whole file")
    ap.add_argument("--allow-repeat", action="append", metavar="WORD", help="a word that may repeat (repeatable)")
    ap.add_argument("--json", action="store_true", help="print findings as JSON")
    ap.add_argument("--config", metavar="FILE", help="TOML config file (default: .cv-lint.toml in the current folder)")
    ap.add_argument("--no-config", action="store_true", help="ignore any .cv-lint.toml")
    ap.add_argument("--list-checks", action="store_true", help="list the checks and exit")
    ap.add_argument("--version", action="version", version=f"cv-lint {VERSION}")
    args = ap.parse_args(argv)

    if args.list_checks:
        for cid, (sev, md, ym, desc) in CHECKS.items():
            default = "md+yaml" if md and ym else "yaml only" if ym else "md only" if md else "opt-in"
            print(f"{cid:20} {sev:8} default: {default:10} {desc}")
        return 0
    if not args.files:
        ap.error("give at least one FILE")

    cfg = {} if args.no_config else load_config(args.config or ".cv-lint.toml", bool(args.config))
    select = split_ids(args.select) if args.select else (
        split_ids(",".join(cfg["select"])) if cfg.get("select") else None)
    ignore = set(split_ids(args.ignore) if args.ignore else
                 split_ids(",".join(cfg["ignore"])) if cfg.get("ignore") else [])
    strict = args.strict if args.strict is not None else bool(cfg.get("strict", False))
    scope = args.stops_scope or cfg.get("stops-scope", "list")
    if scope not in ("list", "file"):
        raise SystemExit("cv-lint: stops-scope must be 'list' or 'file'")
    allow = {w.lower() for w in (args.allow_repeat or cfg.get("allow-repeats") or [])} | DEFAULT_ALLOW_REPEATS

    findings = []
    for name in args.files:
        path = Path(name)
        try:
            src = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            print(f"cv-lint: cannot read {name}: {getattr(e, 'strerror', None) or e}", file=sys.stderr)
            return 2
        src = src.replace("\r\n", "\n")
        is_yaml = path.suffix.lower() in (".yaml", ".yml")
        if select is not None:
            enabled = set(select)
        else:
            enabled = {c for c, (_, md, ym, _) in CHECKS.items() if (ym if is_yaml else md)}
        enabled -= ignore
        if is_yaml:
            findings += lint_yaml(name, src, enabled, allow)
        else:
            findings += lint_markdown(name, src, enabled, allow, scope)

    findings.sort(key=lambda f: (f.file, f.line, f.check))
    errors = sum(1 for f in findings if f.severity == "error" or strict)
    warnings = len(findings) - errors
    fail = errors > 0
    if args.json:
        print(json.dumps({
            "findings": [{"file": f.file, "line": f.line, "severity": "error" if strict else f.severity,
                          "check": f.check, "message": f.message} for f in findings],
            "errors": errors, "warnings": warnings, "ok": not fail}, indent=2))
    else:
        for f in findings:
            sev = "error" if strict else f.severity
            print(f"{f.file}:{f.line}: {sev}: {f.message} [{f.check}]")
        print(f"cv-lint: {errors} error(s), {warnings} warning(s) in {len(args.files)} file(s)", file=sys.stderr)
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
