"""Check `freshness`: files whose last git touch is older than N months."""

import datetime
import math
import os
import subprocess

from .core import Context, Finding, Skipped, check

DAYS_PER_MONTH = 30.4375
SENTINEL = "\x01"


class GitError(Exception):
    pass


def git(repo, *args):
    """Run git against `repo` and return stdout.

    `safe.directory` is set for this one repository on the command line
    (git honours it there), so a mount owned by another user works without
    touching the global git config or trusting any other path.
    """
    cmd = ["git", "-c", "safe.directory=" + repo, "-C", repo,
           "-c", "core.quotePath=false", "-c", "log.showSignature=false", *args]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", check=False)
    except OSError as exc:
        raise GitError("cannot run git: {}".format(exc))
    if proc.returncode != 0:
        raise GitError("git {}: {}".format(
            " ".join(args), proc.stderr.strip() or "exit {}".format(proc.returncode)))
    return proc.stdout


def read_revs(path):
    revs = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.split("#", 1)[0].strip()
            if line:
                revs.append(line.lower())
    return revs


def load_ignored(ctx, repo, path):
    full = []
    for rev in read_revs(path):
        try:
            sha = git(repo, "rev-parse", "--verify", "--quiet", rev + "^{commit}").strip()
        except GitError:
            sha = ""
        if sha:
            full.append(sha)
        else:
            ctx.warn("{}: {}: not a commit in this repository, ignored".format(path, rev))
    return set(full)


def last_touched(repo, wanted, ignored):
    """Map repo-relative path to the UTC date of its latest non-ignored commit.

    A file touched only by ignored commits keeps the latest of those.
    """
    found, fallback = {}, {}
    out = git(repo, "log", "--no-color", "--name-only",
              "--format={}%H %aI".format(SENTINEL), "HEAD")
    sha = when = None
    for line in out.splitlines():
        if line.startswith(SENTINEL):
            sha, stamp = line[1:].split(" ", 1)
            when = (datetime.datetime.fromisoformat(stamp)
                    .astimezone(datetime.timezone.utc).date())
            continue
        if not line or line not in wanted or line in found:
            continue
        if sha in ignored:
            fallback.setdefault(line, when)
            continue
        found[line] = when
        if len(found) == len(wanted):
            break
    for path, when in fallback.items():
        found.setdefault(path, when)
    return found


@check("freshness", "files not touched in git for over --months (opt-in; needs full history)",
       default=False)
def check_freshness(ctx: Context):
    if not os.path.isdir(ctx.cwd):
        raise Skipped("no working directory")
    try:
        top = git(ctx.cwd, "rev-parse", "--show-toplevel").strip()
        top = os.path.realpath(top)
        if git(ctx.cwd, "rev-parse", "--is-shallow-repository").strip() == "true":
            raise Skipped("shallow clone: last-touched dates would be wrong "
                          "(fetch full history; in GitHub Actions set fetch-depth: 0)")
        git(top, "rev-parse", "--verify", "--quiet", "HEAD")
    except GitError as exc:
        raise Skipped("not a usable git repository ({})".format(exc))

    months = int(ctx.options.get("months", 12))
    today = ctx.options.get("today") or datetime.datetime.now(datetime.timezone.utc).date()
    revs_opt = ctx.options.get("ignore_revs_file")
    revs_path = revs_opt or os.path.join(ctx.cwd, ".freshness-ignore-revs")
    ignored = set()
    if revs_opt or os.path.isfile(revs_path):
        try:
            ignored = load_ignored(ctx, top, revs_path)
        except OSError as exc:
            raise SystemExit("docs-lint: error: cannot read ignore-revs file: {}".format(exc))

    by_repo = {os.path.relpath(os.path.realpath(f), top).replace(os.sep, "/"): f
               for f in ctx.files}
    try:
        dates = last_touched(top, set(by_repo), ignored)
    except GitError as exc:
        raise Skipped(str(exc))

    missing = [r for r in by_repo if r not in dates]
    if missing:
        ctx.warn("freshness: {} file(s) not committed yet, skipped".format(len(missing)))
    for repo_rel, full in sorted(by_repo.items()):
        when = dates.get(repo_rel)
        if when is None or (today - when).days <= months * DAYS_PER_MONTH:
            continue
        age = math.floor((today - when).days / DAYS_PER_MONTH)
        yield Finding(ctx.rel(full), 1, "freshness",
                      "last touched {} ({} months ago, limit {})".format(when, age, months))
