# docs-lint

Read-only checks for a tree of Markdown files, shipped as a small container (Python, no browser). It generalises the three checks in `cheat-sheets` (`check-links.py`, `check-ips.py`, `check-freshness.py`) so any repo can run the same thing without copying scripts.

Image: `ghcr.io/modem7/tooling-docs-lint`

## Run

Mount the repo at `/work`. Read-only is enough; nothing is ever written.

```bash
docker run --rm -v "$PWD:/work:ro" ghcr.io/modem7/tooling-docs-lint
docker run --rm -v "$PWD:/work:ro" ghcr.io/modem7/tooling-docs-lint docs/ README.md
docker run --rm -v "$PWD:/work:ro" ghcr.io/modem7/tooling-docs-lint --check freshness --months 6
```

```text
docs-lint [options] [PATH ...]
```

`PATH` is a file or directory (default: the current directory, `/work`). Dot-directories and `node_modules` are skipped while walking, and symlinks that point outside the walked directory are ignored. Paths in the report are relative to `/work`.

Exit status: `0` clean, `1` a check found a problem, `2` usage or setup error (or every selected check was skipped).

## Checks

| Check | Default | What it flags |
| --- | --- | --- |
| `links` | on | Relative links and images to files that do not exist, and `#anchor` fragments on `.md` targets (including same-file links) that match no heading (GitHub-style slugs, repeated headings get `-1`, `-2`). Inline and reference-style links. Links in code blocks and code spans, external URLs and `/root-relative` paths are not checked. |
| `empty` | on | Empty files, and files holding only a title. |
| `ips` | on | Public-looking IPv4 addresses. Never flagged: documentation ranges (`192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`), private, loopback, link-local, CGNAT and multicast ranges, netmasks, and a few well-known public DNS resolvers. |
| `wikilinks` | off | `[[wikilinks]]`, for repos that want relative Markdown links instead. POSIX classes such as `[[:alpha:]]` and anything in code are ignored. |
| `macs` | off | MAC addresses (`aa:bb:cc:dd:ee:ff` or with `-`). Allowed: all-zero, broadcast and the documentation range `00:00:5e:00:53:xx`. |
| `freshness` | off | Files whose last git commit is older than `--months` (default 12). Needs full history. |

Select with `--check links,ips` (repeatable) and drop with `--skip ips`. `--exclude GLOB` removes files from every check.

Every check scans Markdown (`*.md`) files only, except that `ips --ip-all-files` scans every text file under `PATH`: the tracked files when it is a git repository (dot-directories such as `.github/` included), otherwise everything except `.git` and `node_modules`. Binary files are skipped. Use `--exclude` for files that should never be scanned, for example `--exclude 'site/static/*'`.

### Allowing an address

`ips` reads `.ip-allowlist` from the current directory (change with `--allowlist FILE`; a missing file is fine). One entry per line, `#` starts a comment:

```text
# placeholder vendor address, only in this file
198.51.100.0/25
55.66.77.88 guides/setup.md
```

An entry is an IP or CIDR, optionally followed by a path glob matched against the file's path relative to `/work`. A line containing `docs-lint: ignore` is skipped by `ips` and `macs` (the cheat-sheets marker `ip-scan: ignore` also works).

### Freshness

The date of a file is the author date of the newest commit that touched it (paths as they are now; renames are not followed). Commits listed in `.freshness-ignore-revs` (or `--ignore-revs-file`) are skipped, so a bulk edit does not make everything look new. Use `--today YYYY-MM-DD` to measure from a fixed date.

- **Shallow clones** give wrong dates, so the check is skipped with a warning (set `fetch-depth: 0` on `actions/checkout`). If it was the only check selected, the run exits `2`; next to other checks it does not fail the run.
- **Mounts owned by another user** would normally trip git's `dubious ownership` error. The check passes `safe.directory` for that one repository on the git command line only. Global git config is never changed and no other path is trusted.
- Files not committed yet are skipped with a warning.

## Output

Text, one line per problem, then a summary:

```text
guides/setup.md:12: [links] broken anchor: ../README.md#nope
FAIL: 1 problem(s) in 1 of 4 file(s) (links, empty, ips)
```

`--json` prints `{"ok", "files_checked", "checks": {name: {status, ...}}, "warnings", "findings": [{path, line, check, message}]}` instead. Warnings go to stderr in text mode.

## Adding a check

Each check is a function that takes a `Context` (the files, options, a `read` helper) and yields `Finding(path, line, check, message)`, registered with `@check(name, summary, default=...)` in `docs_lint/`. Import the module in `docs_lint/checks.py` and it appears in `--check`, `--skip`, `--help` and the JSON report. A check that cannot run raises `Skipped`. Content checks such as the `cv-template` warnings (em dashes, inconsistent full stops) fit this shape.

## Test

```bash
docker build -t tooling-docs-lint:dev docs-lint && docs-lint/smoke-test.sh tooling-docs-lint:dev
```

The smoke test runs the clean sample in `examples/good/` (must pass) and each tree in `examples/bad/` (broken link, broken anchor, empty file, public IP, MAC address; each must fail). It then builds a throwaway git repo with an old commit to test freshness, a foreign-owned mount and a shallow clone. All data in `examples/` is fictional; the public-looking address in `bad/public-ip` is a made-up sequence that the check exists to catch.

## Limits

- `ips` scans only Markdown unless `--ip-all-files` is given.
- IPv4 only; no IPv6.
- HTML `<a href>` links and setext (`===`) headings are not understood.
- Link text spanning lines is not matched.
