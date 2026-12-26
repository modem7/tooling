#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Read-only baseline compliance check against the modem7/DefaultRepo standard.

Usage: repo-check [options] [PATH]      (PATH defaults to the current directory)

Exit status: 0 clean (warnings allowed), 1 a check failed, 2 usage or setup error.
The rules live in rules.json next to this script; --rules FILE replaces them.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_RULES = Path(__file__).with_name("rules.json")


@dataclass
class Finding:
    path: str
    check: str
    message: str
    level: str = "error"  # "error" fails the run, "warning" does not


class Skipped(Exception):
    """A check that cannot run here."""


class Ctx:
    def __init__(self, root: Path, rules: dict, today: dt.date, name: str | None):
        self.root, self.rules, self.today, self.name = root, rules, today, name

    def read(self, rel: str) -> str | None:
        p = self.root / rel
        if not p.is_file():
            return None
        return p.read_text(encoding="utf-8", errors="replace")


CHECKS: dict[str, tuple[str, object]] = {}


def check(name: str, summary: str):
    def deco(fn):
        CHECKS[name] = (summary, fn)
        return fn
    return deco


@check("files", "baseline files and folders are present")
def c_files(ctx: Ctx):
    for rel in ctx.rules["files"]:
        p = ctx.root / rel.rstrip("/")
        if rel.endswith("/"):
            if not p.is_dir() or not any(p.iterdir()):
                yield Finding(rel, "files", "missing or empty folder")
        elif not p.is_file():
            hint = ""
            if rel == "LICENSE":
                alt = [x.name for x in ctx.root.iterdir() if x.name.upper().startswith(("LICENSE", "LICENCE"))]
                if alt:
                    hint = f" (found {', '.join(sorted(alt))}; the file must be named LICENSE)"
            yield Finding(rel, "files", "missing" + hint)


@check("settings", ".github/settings.yml extends .github, keeps the repository block, no labels")
def c_settings(ctx: Ctx):
    s = ctx.rules["settings"]
    rel = s["path"]
    text = ctx.read(rel)
    if text is None:
        return  # the files check reports a missing file
    first = next((ln.strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")), "")
    if first != f"_extends: {s['extends']}":
        yield Finding(rel, "settings", f"first line must be '_extends: {s['extends']}'")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        yield Finding(rel, "settings", f"not valid YAML: {str(e).splitlines()[0]}")
        return
    if not isinstance(data, dict):
        yield Finding(rel, "settings", "not a YAML mapping")
        return
    if data.get("_extends") != s["extends"]:
        yield Finding(rel, "settings", f"_extends must be {s['extends']!r}")
    repo = data.get("repository")
    if not isinstance(repo, dict):
        yield Finding(rel, "settings", "missing 'repository:' block")
        repo = {}
    else:
        missing = [k for k in s["repository_keys"] if k not in repo]
        if missing:
            yield Finding(rel, "settings", "repository block is missing: " + ", ".join(missing))
    for key, want in s["repository_values"].items():
        if key in repo and repo[key] != want:
            yield Finding(rel, "settings", f"repository.{key} must be {json.dumps(want)}, found {json.dumps(repo[key])}")
    for key, why in s["forbidden_keys"].items():
        if key in data:
            yield Finding(rel, "settings", f"has a '{key}:' block: {why}")


@check("gitignore", ".gitignore carries the required lines (.desloppify/)")
def c_gitignore(ctx: Ctx):
    text = ctx.read(".gitignore")
    if text is None:
        return
    lines = {ln.strip() for ln in text.splitlines()}
    for want in ctx.rules["gitignore"]["required_lines"]:
        if want not in lines:
            yield Finding(".gitignore", "gitignore", f"missing line: {want}")


@check("license", "LICENSE is MIT, or AGPL with a NOTICE, with a current copyright year")
def c_license(ctx: Ctx):
    cfg = ctx.rules["license"]
    text = ctx.read("LICENSE")
    if text is None:
        return
    lines = text.splitlines()
    rel = "LICENSE"
    if lines and lines[0].strip() == "GNU AFFERO GENERAL PUBLIC LICENSE":
        # The AGPL text carries no holder of its own: that line lives in NOTICE.
        rel = "NOTICE"
        notice = ctx.read(rel)
        if notice is None:
            yield Finding(rel, "license", "an AGPL repo needs a NOTICE with the copyright line")
            return
        lines = notice.splitlines()
    elif not lines or lines[0].strip() != "MIT License" or cfg["spdx_text"] not in text:
        yield Finding("LICENSE", "license", "not the MIT licence text (first line 'MIT License')")
    m = None
    found = ""
    for i, ln in enumerate(lines, 1):
        if ln.startswith("Copyright"):
            found = ln.strip()
            holders = "|".join(map(re.escape, cfg["holders"]))
            m = re.fullmatch(rf"Copyright \(c\) (\d{{4}})(?:-(\d{{4}}))? (?:{holders})", found)
            if not m:
                yield Finding(rel, "license", f"line {i}: expected 'Copyright (c) <year> {cfg['holders'][0]}'")
            break
    else:
        yield Finding(rel, "license", "no copyright line")
        return
    if m:
        start, end = int(m.group(1)), int(m.group(2) or m.group(1))
        year = ctx.today.year
        if end != year or start > end:
            yield Finding(rel, "license", f"copyright year must be {year} or a range ending {year}: {found!r}")


@check("renovate", "renovate.json extends the shared preset")
def c_renovate(ctx: Ctx):
    text = ctx.read("renovate.json")
    if text is None:
        return
    want = ctx.rules["renovate"]["extends"]
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        yield Finding("renovate.json", "renovate", f"not valid JSON: {e}")
        return
    ext = data.get("extends") if isinstance(data, dict) else None
    if not isinstance(ext, list) or want not in ext:
        yield Finding("renovate.json", "renovate", f"extends must include {want}")


@check("wakatime", ".wakatime-project matches the folder name (warning only)")
def c_wakatime(ctx: Ctx):
    text = ctx.read(".wakatime-project")
    if text is None:
        return
    if not ctx.name:
        raise Skipped("repo folder name unknown (the mount is called 'work'); pass --name")
    got = text.splitlines()[0].strip() if text.strip() else ""
    if got != ctx.name:
        yield Finding(".wakatime-project", "wakatime", f"is {got!r}, folder is {ctx.name!r}", "warning")


@check("extras", "no copied FUNDING.yml and no branch-protection config")
def c_extras(ctx: Ctx):
    for rel, why in ctx.rules["forbidden_files"].items():
        if (ctx.root / rel).exists():
            yield Finding(rel, "extras", why)


def git(root: Path, *args: str) -> bytes:
    # safe.directory is given for this one repository on the command line only.
    # The repo is untrusted, so repo-controlled config that runs programs is
    # switched off on the command line, which outranks the repo's own config.
    argv = ["git", "-c", f"safe.directory={root}",
            "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
            "-c", "core.pager=cat", "-c", "core.sshCommand=false",
            "-C", str(root), *args]
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": "/nonexistent",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}
    return subprocess.run(argv, capture_output=True, check=True, env=env).stdout


@check("gitattributes", ".gitattributes has the default rule; no CRLF in the index without an eol=crlf rule")
def c_gitattributes(ctx: Ctx):
    text = ctx.read(".gitattributes")
    if text is None:
        return
    want = ctx.rules["gitattributes"]["default_rule"]
    rules = [" ".join(ln.split()) for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if want not in rules:
        yield Finding(".gitattributes", "gitattributes", f"missing default rule: {want}")
    if not (ctx.root / ".git").exists():
        raise Skipped("not a git checkout, index line endings not checked")
    try:
        out = git(ctx.root, "ls-files", "--eol", "-z")
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        raise Skipped(f"git failed, index line endings not checked ({type(e).__name__})")
    for rec in out.split(b"\0"):
        if not rec:
            continue
        meta, _, path = rec.decode("utf-8", "replace").partition("\t")
        if meta.split()[0] in ("i/crlf", "i/mixed") and "attr/" in meta and "eol=crlf" not in meta:
            yield Finding(path, "gitattributes", f"CRLF in the index ({meta.split()[0]}) but no eol=crlf rule")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="repo-check", description="Check a repo against the modem7/DefaultRepo baseline (read-only).")
    ap.add_argument("path", nargs="?", default=".", help="repo root (default: current directory)")
    ap.add_argument("--check", action="append", metavar="NAMES", help="run only these checks (comma-separated, repeatable)")
    ap.add_argument("--skip", action="append", metavar="NAMES", help="skip these checks (comma-separated, repeatable)")
    ap.add_argument("--list", action="store_true", help="list the checks and exit")
    ap.add_argument("--json", action="store_true", help="print a JSON report")
    ap.add_argument("--today", metavar="YYYY-MM-DD", help="treat this as today (for the LICENSE year)")
    ap.add_argument("--name", help="repo folder name for the wakatime check (default: folder name of PATH)")
    ap.add_argument("--rules", metavar="FILE", help=f"rules file (default: {DEFAULT_RULES})")
    a = ap.parse_args(argv)

    def die(msg: str) -> int:
        print(f"error: {msg}", file=sys.stderr)
        return 2

    if a.list:
        for n, (s, _) in CHECKS.items():
            print(f"{n:<14}{s}")
        return 0
    split = lambda vals: [x.strip() for v in vals or [] for x in v.split(",") if x.strip()]
    sel, skip = split(a.check), split(a.skip)
    for n in sel + skip:
        if n not in CHECKS:
            return die(f"unknown check {n!r} (see --list)")
    names = [n for n in (sel or CHECKS) if n not in skip]
    if not names:
        return die("every check was skipped")
    try:
        today = dt.date.fromisoformat(a.today) if a.today else dt.date.today()
    except ValueError:
        return die(f"--today must be YYYY-MM-DD, got {a.today!r}")
    root = Path(a.path)
    try:
        if not root.is_dir():
            return die(f"not a directory: {a.path}")
        root = root.resolve()
        next(root.iterdir(), None)
    except OSError as e:
        return die(f"cannot read {a.path}: {e.strerror or e}")
    try:
        rules = json.loads(Path(a.rules or DEFAULT_RULES).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return die(f"cannot read rules: {e}")
    name = a.name or (root.name if root.name not in ("work", "") else None)

    ctx = Ctx(root, rules, today, name)
    findings: list[Finding] = []
    status: dict[str, str] = {}
    notes: list[str] = []
    for n in names:
        got: list[Finding] = []
        skipped = None
        try:
            for f in CHECKS[n][1](ctx):
                got.append(f)
        except Skipped as e:
            skipped = e  # keep what was found before the check had to stop
        except KeyError as e:
            return die(f"rules file lacks {e} needed by check {n!r}")
        except OSError as e:
            return die(f"cannot read {e.filename or 'the repo'}: {e.strerror or e}")
        findings += got
        status[n] = "fail" if any(f.level == "error" for f in got) else ("warn" if got else "ok")
        if skipped:
            notes.append(f"{n}: partly skipped: {skipped}")
            if not got:
                status[n] = "skipped"
    errors = [f for f in findings if f.level == "error"]
    ok = not errors
    if names and all(s == "skipped" for s in status.values()):
        return die("every selected check was skipped: " + "; ".join(notes))

    if a.json:
        print(json.dumps({"ok": ok, "path": str(root), "checks": status, "notes": notes,
                          "findings": [f.__dict__ for f in findings]}, indent=2))
    else:
        for f in findings:
            tag = "warning: " if f.level == "warning" else ""
            print(f"{f.path}: [{f.check}] {tag}{f.message}")
        for n in notes:
            print(f"note: {n}", file=sys.stderr)
        warns = len(findings) - len(errors)
        extra = f", {warns} warning(s)" if warns else ""
        print(f"{'OK' if ok else 'FAIL'}: {len(errors)} problem(s){extra} ({', '.join(names)})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
