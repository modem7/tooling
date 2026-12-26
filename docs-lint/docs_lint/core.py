# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Shared types: findings, the check registry and the run context."""

import fnmatch
import os
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional

SKIP_DIRS = {"node_modules"}


@dataclass(frozen=True)
class Finding:
    path: str  # relative to the working directory, forward slashes
    line: int
    check: str
    message: str


class Skipped(Exception):
    """Raised by a check that cannot run here (for example no git history)."""


@dataclass
class Context:
    """What every check receives. Checks only read; none writes to disk."""

    cwd: str
    files: List[str]  # absolute paths of the Markdown files to check
    options: Dict[str, object] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    paths: List[str] = field(default_factory=list)  # PATH arguments as given
    exclude: List[str] = field(default_factory=list)
    _text_files: Optional[List[str]] = None

    def rel(self, path: str) -> str:
        return os.path.relpath(path, self.cwd).replace(os.sep, "/")

    def read(self, path: str) -> str:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()

    def warn(self, message: str) -> None:
        self.warnings.append(message)


CheckFn = Callable[[Context], Iterable[Finding]]


@dataclass(frozen=True)
class Check:
    name: str
    summary: str
    default: bool
    run: CheckFn


REGISTRY: Dict[str, Check] = {}


def check(name: str, summary: str, default: bool = True):
    """Register a check. Adding a new one is a new module with this decorator
    plus one import in checks.py; the CLI picks it up from the registry."""

    def wrap(fn: CheckFn) -> CheckFn:
        REGISTRY[name] = Check(name, summary, default, fn)
        return fn

    return wrap


def excluded(rel_path: str, patterns: Iterable[str]) -> bool:
    return any(fnmatch.fnmatchcase(rel_path, p) for p in patterns)


def find_markdown(paths: Iterable[str], cwd: str, exclude: Iterable[str]) -> List[str]:
    """Expand files and directories into sorted absolute .md paths.

    Dot-directories and node_modules are skipped while walking, and symlinked
    files that resolve outside the walked directory are ignored. A file named
    explicitly is always taken (unless excluded).
    """
    exclude = list(exclude)
    found = set()
    for p in paths:
        full = os.path.abspath(os.path.join(cwd, p))
        if os.path.isfile(full):
            found.add(full)
        elif os.path.isdir(full):
            root_real = os.path.realpath(full)
            for dirpath, dirnames, filenames in os.walk(full):
                dirnames[:] = sorted(
                    d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS
                )
                for name in filenames:
                    f = os.path.join(dirpath, name)
                    if not name.lower().endswith(".md"):
                        continue
                    # A symlink leading outside the walked tree is not read.
                    if os.path.commonpath([root_real, os.path.realpath(f)]) != root_real:
                        continue
                    found.add(f)
        else:
            raise FileNotFoundError(p)
    rel = lambda f: os.path.relpath(f, cwd).replace(os.sep, "/")
    return sorted(f for f in found if not excluded(rel(f), exclude))


def is_text(path: str) -> bool:
    try:
        with open(path, "rb") as fh:
            return b"\0" not in fh.read(8192)
    except OSError:
        return False


def find_text_files(ctx: "Context") -> List[str]:
    """Every non-binary file under the PATH arguments, dot-directories included.

    Uses `git ls-files` when the tree is a git repository (so ignored and
    build files are left out), otherwise walks the tree skipping .git and
    node_modules. Cached on the context.
    """
    if ctx._text_files is not None:
        return ctx._text_files
    from .gitutil import tracked_files  # local import: git is optional

    roots = [os.path.abspath(os.path.join(ctx.cwd, p)) for p in (ctx.paths or ["."])]
    tracked = tracked_files(ctx.cwd)
    found = set()
    for root in roots:
        if os.path.isfile(root):
            found.add(root)
            continue
        if tracked is not None:
            for rel in tracked:
                f = os.path.join(ctx.cwd, rel)
                if f == root or f.startswith(root.rstrip(os.sep) + os.sep):
                    found.add(f)
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d != ".git" and d not in SKIP_DIRS)
            found.update(os.path.join(dirpath, n) for n in filenames)
    real_roots = [os.path.realpath(r) for r in roots]
    out = []
    for f in sorted(found):
        real = os.path.realpath(f)
        # A symlink leading outside the given paths is not read.
        if not any(os.path.commonpath([r, real]) == r for r in real_roots):
            continue
        if os.path.isfile(f) and not excluded(ctx.rel(f), ctx.exclude) and is_text(f):
            out.append(f)
    ctx._text_files = out
    return out
