# repo-check

Read-only check that a repo still matches the [`modem7/DefaultRepo`](https://github.com/modem7/DefaultRepo) baseline: the starter files are there, `settings.yml` extends `.github`, the licence year is current and so on. It is the checklist from the `creating-repos` skill and the DefaultRepo README, as code.

Image: `ghcr.io/modem7/tooling-repo-check`

## Run

Mount the repo at `/work`. Read-only is enough; nothing is ever written.

```bash
docker run --rm -v "$PWD:/work:ro" ghcr.io/modem7/tooling-repo-check --name "$(basename "$PWD")"
docker run --rm -v "$PWD:/work:ro" ghcr.io/modem7/tooling-repo-check --skip wakatime --json
```

```text
repo-check [options] [PATH]
```

Options: `--check NAMES` and `--skip NAMES` (comma-separated, repeatable), `--list`, `--json`, `--today YYYY-MM-DD` (for the licence year), `--name NAME` (the repo's folder name), `--rules FILE`.

Exit status: `0` clean (warnings allowed), `1` a check failed, `2` usage or setup error (unknown check, bad date, unreadable rules, or every selected check was skipped).

Pass `--name` when you mount at `/work`: inside the container the folder is always called `work`, so without it the `wakatime` check is skipped with a note.

## Checks

| Check | What it flags |
| --- | --- |
| `files` | Missing baseline files: `.gitattributes`, `.editorconfig`, `.gitignore`, `.wakatime-project`, `LICENSE`, `CONTRIBUTING.md`, `renovate.json`, `.github/CODEOWNERS`, `.github/PULL_REQUEST_TEMPLATE.md`, `.github/ISSUE_TEMPLATE/` (non-empty), `.github/workflows/autoassign.yml`, `.github/settings.yml`. A `LICENCE.txt` or similar is named in the message. |
| `settings` | `.github/settings.yml` whose first line is not `_extends: .github`, a `repository:` block missing any DefaultRepo key, `default_branch` not `master`, `delete_branch_on_merge` not `true`, a `labels:` block, or a `branches:` block (branch protection). |
| `gitignore` | `.gitignore` without `.desloppify/`. |
| `license` | `LICENSE` that is neither the MIT text nor the AGPL (which needs a `NOTICE` holding the line), or whose line is not `Copyright (c) <year> Alex Lane (modem7)` (the short `modem7` is also accepted) with the year equal to today's year or a range ending in it. |
| `renovate` | `renovate.json` that does not extend `github>modem7/renovate-config` (extra presets are fine). |
| `wakatime` | `.wakatime-project` that differs from the folder name. **Warning only**: printed, but exit stays `0`. |
| `extras` | A copied `FUNDING.yml` (it is inherited from `modem7/.github`), or branch-protection config (`.github/rulesets/`, `.github/branch-protection.yml`). |
| `gitattributes` | `.gitattributes` without the default `* text=auto eol=lf` rule, and files committed with CRLF line endings that have no `eol=crlf` rule (from `git ls-files --eol`). The CRLF part needs a git checkout and is skipped with a note otherwise. |

### From `gitattributes_check.py`

`claude-config/scripts/gitattributes_check.py` answers a different question: "would swapping in this new `.gitattributes` change anything real?", by cloning the repo, diffing `git check-attr` before and after and running `git add --renormalize`. That is a migration tool and needs a replacement file, so it is not folded in. What is generic and now lives in the `gitattributes` check is the state check (default rule present, no CRLF in the index without a rule). Left out: the attribute diff, the renormalize dry run and the shared clone.

## Output

```text
LICENSE: [license] copyright year must be 2026 or a range ending 2026: 'Copyright (c) 2022 modem7'
.wakatime-project: [wakatime] warning: is 'ChangeMe', folder is 'my-repo'
FAIL: 1 problem(s), 1 warning(s) (files, settings, ...)
```

`--json` prints `{"ok", "path", "checks": {name: ok|warn|fail|skipped}, "notes", "findings": [{path, check, message, level}]}`. Notes (skipped checks) go to stderr in text mode.

## Updating the rules

The standard is data, not a copy of DefaultRepo's files: [`rules.json`](rules.json) lists the required files, the `repository:` keys and their fixed values, forbidden keys and files, the `.gitignore` lines, the licence holders and the Renovate preset. When DefaultRepo changes (a new baseline file, a new settings key), edit that file and the matching bad fixture, nothing else. To try a rule change without rebuilding, mount a file and pass `--rules`:

```bash
docker run --rm -v "$PWD:/work:ro" -v "$PWD/my-rules.json:/rules.json:ro" ghcr.io/modem7/tooling-repo-check --rules /rules.json
```

A new kind of check is a function decorated with `@check(name, summary)` in `repo_check.py` that yields `Finding(path, check, message)` (`level="warning"` for a non-failing one).

## Test

```bash
docker build -t tooling-repo-check:dev repo-check && repo-check/smoke-test.sh tooling-repo-check:dev
```

The smoke test runs the compliant tree in `examples/good/` (must pass) and each variant in `examples/bad/` (each must fail with its own message), then covers `--check`/`--skip`, usage errors, the year rule with a fixed `--today`, the warning-only wakatime check, and CRLF detection in a throwaway git repo owned by another user. Everything in `examples/` is fictional.
