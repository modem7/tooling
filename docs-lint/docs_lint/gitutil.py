# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Read-only git helpers shared by checks."""

import os
import subprocess
from typing import List, Optional


def run_git(repo: str, *args: str) -> subprocess.CompletedProcess:
    """Run git against `repo`. `safe.directory` is set for this one path on
    the command line only, so a mount owned by another user works without
    touching global git config or trusting any other path."""
    cmd = ["git", "-c", "safe.directory=" + repo, "-C", repo,
           "-c", "core.quotePath=false", "-c", "log.showSignature=false", *args]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", check=False)


def tracked_files(cwd: str) -> Optional[List[str]]:
    """Paths (relative to cwd) of tracked files, or None if cwd is not in a
    usable git repository."""
    try:
        top = run_git(cwd, "rev-parse", "--show-toplevel")
        if top.returncode != 0:
            return None
        listed = run_git(cwd, "ls-files", "-z", "--full-name")
    except OSError:
        return None
    if listed.returncode != 0:
        return None
    top_dir = os.path.realpath(top.stdout.strip())
    rels = []
    for name in listed.stdout.split("\0"):
        if name:
            rels.append(os.path.relpath(os.path.join(top_dir, name), os.path.realpath(cwd)))
    return sorted(set(rels))
