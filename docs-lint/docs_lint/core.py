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
