# wait-ci

Waits for the checks of a GitHub pull request or commit to finish, then exits `0` (all passed), `1` (something failed) or `3` (timed out), printing a short summary of the failing checks. It generalises `docker-borgmatic`'s `scripts/wait-for-ci.sh`, which waited on one named workflow with `curl`; this one waits on every check run and commit status of the commit, using `gh`.

Image: `ghcr.io/modem7/tooling-wait-ci`

> **Not for agents.** This is for your own terminal and for CI or automation (for example a release step that must not publish from a red commit). Agent sessions must not run it to poll CI: Auto-fix and the desktop app deliver CI events, and `gh pr checks` read once is enough.

## Run

It needs a token in the environment: `GH_TOKEN`. It is never a flag, never printed and never stored in the image.

```bash
docker run --rm -e GH_TOKEN ghcr.io/modem7/tooling-wait-ci modem7/tooling --pr 14
docker run --rm -e GH_TOKEN ghcr.io/modem7/tooling-wait-ci modem7/tooling --sha "$(git rev-parse HEAD)" --timeout 1800
```

```text
wait-ci [options] OWNER/REPO (--pr NUMBER | --sha SHA)
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--pr N` / `--sha SHA` | | One is required. A PR is followed to its current head, so a push mid-wait is picked up. |
| `--timeout SECS` | 2700 | Give up with exit `3`. |
| `--appear-timeout SECS` | 600 | Exit `3` if no check exists at all by then (CI that never started is not a pass). |
| `--interval SECS` | 30 (minimum 5) | Time between reads when events are not in use. |
| `--settle SECS` | 20 | When everything has passed, wait this long and read again, so a workflow that starts a moment later is not missed. |
| `--no-fail-fast` | off | After a failure, still wait for the other checks before exiting `1`. |

Exit status: `0` all checks passed (`success`, `neutral` and `skipped` count as passed), `1` a check failed (`failure`, `cancelled`, `timed_out`, `action_required` and so on) or the GitHub API failed five reads in a row, `2` usage error or no token, `3` timeout. A re-run replaces the earlier run of the same check name.

```text
waiting: 2 pending, 3 passed (95s)        <- stderr, only when it changes
FAIL: 1 of 6 check(s) failed on 0123456789ab
  build-and-test (md2pdf): failure  https://github.com/.../actions/runs/1
still pending:
  build-and-test (docs-lint): in_progress  https://github.com/.../runs/2
```

## How it waits

- **Pull request:** `gh event listen` on the check-suite and head-changed events, re-reading the checks after each one. It never waits longer than five minutes per slice, so a missed event costs little. If `gh event listen` is missing or fails, it falls back to reading every `--interval` seconds, once, with a note.
- **Commit (`--sha`):** there is no event feed for a bare commit, so it reads every `--interval` seconds (default 30, never under 5) until `--timeout`. This is a deliberate slow poll with a hard stop, for a terminal or a pipeline, not a tight loop.

Checks are read from the check-runs API plus legacy commit statuses (which is how some external CI reports).

## Container or script?

The logic is one Bash script, `wait-ci.sh`; it needs only `gh` (2.107 or newer for events) and `jq`. On your own machine, running the script directly is the better shape: `gh` is already installed and logged in, and a container adds nothing. The image is for pipelines that have Docker but not `gh` (Woodpecker steps, for example) and pins a checked `gh` release. Both are the same code.

## Test

```bash
docker build -t tooling-wait-ci:dev wait-ci && wait-ci/smoke-test.sh tooling-wait-ci:dev
```

No network and no real token. `tests/gh` is a stub `gh` that plays GitHub from files: it returns pending then success, failure, a failing re-run, legacy statuses, a check that never finishes, no checks at all, a late-starting workflow and a failing API, with and without `gh event listen`. The test asserts exit codes `0`, `1`, `2` and `3`, the summary text, that the token never appears in output or in `gh`'s arguments, and that none is baked into the image. It takes about a minute because of real (short) waits.

`GH_VERSION` in the `Dockerfile` pins the `gh` release; the image build checks it against the release's published checksums.
