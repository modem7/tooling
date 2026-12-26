# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Command line: docs-lint [options] [PATH ...]."""

import argparse
import datetime
import json
import os
import sys

from . import __version__, checks  # noqa: F401  (checks registers everything)
from .core import REGISTRY, Context, Skipped, find_markdown


def csv(value):
    return [v.strip() for v in value.split(",") if v.strip()]


def parse_date(value):
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError("invalid date {!r}, expected YYYY-MM-DD".format(value))


def months_arg(value):
    try:
        n = int(value)
    except ValueError:
        n = -1
    if n < 0:
        raise argparse.ArgumentTypeError("must be a whole number, 0 or more")
    return n


def build_parser():
    names = ", ".join(REGISTRY)
    defaults = ", ".join(c.name for c in REGISTRY.values() if c.default)
    p = argparse.ArgumentParser(
        prog="docs-lint",
        description="Check Markdown trees. Read-only. Exit 0 when clean, 1 when a "
                    "check finds a problem, 2 on a usage or setup error.",
        epilog="checks:\n" + "\n".join(
            "  {:<10} {}".format(c.name, c.summary)
            for c in REGISTRY.values()),
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("paths", nargs="*", metavar="PATH",
                   help="files or directories to check (default: current directory)")
    p.add_argument("--check", action="append", type=csv, metavar="NAME[,NAME]",
                   help="run only these checks; repeatable. Default: {}. Available: {}"
                        .format(defaults, names))
    p.add_argument("--skip", action="append", type=csv, metavar="NAME[,NAME]",
                   help="do not run these checks; repeatable")
    p.add_argument("--exclude", action="append", default=[], metavar="GLOB",
                   help="skip files whose path (relative to the current directory) "
                        "matches; repeatable")
    p.add_argument("--allowlist", default=".ip-allowlist", metavar="FILE",
                   help="ips: allowlist of IP or CIDR [path-glob] per line "
                        "(default: .ip-allowlist; ignored if missing)")
    p.add_argument("--ip-all-files", action="store_true",
                   help="ips: scan every text file under PATH (tracked files when in a git "
                        "repo), not only Markdown")
    p.add_argument("--months", type=months_arg, default=12, metavar="N",
                   help="freshness: flag files not touched for over N months (default 12)")
    p.add_argument("--today", type=parse_date, metavar="YYYY-MM-DD",
                   help="freshness: date to measure age from (default: today, UTC)")
    p.add_argument("--ignore-revs-file", metavar="FILE",
                   help="freshness: commits to skip, one SHA per line "
                        "(default: .freshness-ignore-revs if present)")
    p.add_argument("--json", action="store_true", help="print a JSON report instead of text")
    p.add_argument("--version", action="version", version="docs-lint " + __version__)
    return p


def flatten(groups):
    return [n for g in (groups or []) for n in g]


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    selected = flatten(args.check) or [c.name for c in REGISTRY.values() if c.default]
    skipped_by_user = flatten(args.skip)
    for name in selected + skipped_by_user:
        if name not in REGISTRY:
            parser.error("unknown check {!r} (available: {})".format(name, ", ".join(REGISTRY)))
    selected = [n for n in selected if n not in skipped_by_user]
    if not selected:
        parser.error("no checks left to run")

    cwd = os.getcwd()
    try:
        files = find_markdown(args.paths or ["."], cwd, args.exclude)
    except FileNotFoundError as exc:
        print("docs-lint: error: no such file or directory: {}".format(exc), file=sys.stderr)
        return 2

    ctx = Context(cwd=cwd, files=files, paths=args.paths, exclude=args.exclude, options={
        "allowlist": args.allowlist, "ip_all_files": args.ip_all_files, "months": args.months, "today": args.today,
        "ignore_revs_file": args.ignore_revs_file})

    findings, status = [], {}
    for name in selected:
        try:
            got = sorted(REGISTRY[name].run(ctx), key=lambda f: (f.path, f.line, f.message))
        except Skipped as exc:
            status[name] = {"status": "skipped", "reason": str(exc)}
            ctx.warn("{}: skipped: {}".format(name, exc))
            continue
        findings.extend(got)
        status[name] = {"status": "failed" if got else "ok", "findings": len(got)}
    findings.sort(key=lambda f: (f.path, f.line, f.check))

    ran = [n for n in selected if status[n]["status"] != "skipped"]
    failed = bool(findings)
    code = 1 if failed else (2 if not ran else 0)

    if args.json:
        json.dump({"ok": code == 0, "files_checked": len(files), "checks": status,
                   "warnings": ctx.warnings,
                   "findings": [f.__dict__ for f in findings]}, sys.stdout, indent=2)
        print()
    else:
        for f in findings:
            print("{}:{}: [{}] {}".format(f.path, f.line, f.check, f.message))
        for w in ctx.warnings:
            print("warning: " + w, file=sys.stderr)
        if failed:
            bad = len({f.path for f in findings})
            print("FAIL: {} problem(s) in {} of {} file(s) ({})".format(
                len(findings), bad, len(files), ", ".join(ran)))
        elif ran:
            print("OK: {} file(s) checked ({}), no problems".format(len(files), ", ".join(ran)))
        else:
            print("ERROR: every selected check was skipped", file=sys.stderr)
    return code
