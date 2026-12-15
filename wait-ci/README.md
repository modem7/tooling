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

## release-check

After a `<tool>-v<version>` tag is pushed, confirm the release worked: the `release.yml` run for that tag succeeded, and `ghcr.io/<owner>/<repo>-<tool>:<version>` and `:latest` pull anonymously (the package is public).

```bash
docker run --rm -e GH_TOKEN ghcr.io/modem7/tooling-wait-ci release-check wait-ci-v0.2.0
```

```text
wait-ci release-check TAG [--repo OWNER/REPO] [--workflow FILE] [--timeout SECS] [--appear-timeout SECS] [--interval SECS]
```

Defaults: `--repo modem7/tooling`, `--workflow release.yml`, `--timeout 1800`, `--appear-timeout 300` (exit `3` if no run for the tag appears), `--interval 30` (minimum 5; a slow poll with a hard stop, like `--sha`). The image path is `ghcr.io/<owner>/<repo-name>-<tool>`, lower-cased.

Exit status: `0` run succeeded and both images pull anonymously, `1` the run did not succeed (any conclusion other than `success`), or an image is missing (404), not anonymously pullable (401 or 403), or the registry failed, `2` usage error, `3` timeout.

```text
run:   success  https://github.com/modem7/tooling/actions/runs/1
image: ghcr.io/modem7/tooling-wait-ci:0.2.0  anonymous pull ok
image: ghcr.io/modem7/tooling-wait-ci:latest  anonymous pull ok
PASS: wait-ci-v0.2.0 released: run succeeded, :0.2.0 and :latest pull anonymously
```

- The tag must match `^[a-z0-9-]+-v[0-9]+\.[0-9]+\.[0-9]+$` (so `-rc1` tags are refused); it is checked before anything runs. The run is found by `gh run list --workflow release.yml --branch <tag>`; the newest run for the tag counts.
- `GH_TOKEN` is used for `gh` only. The image check asks `ghcr.io/token` for an anonymous pull token and reads the manifest with that, never with `GH_TOKEN`, so a private package fails. The registry token goes to `curl` on stdin, not its arguments, and nothing is printed.
- Limit: GHCR answers 401 for a package that does not exist as well as for a private one, so 401 and 403 are reported as "private, or does not exist". If the run succeeded, private is the likely cause. Only the manifest is read (no layers are pulled), so it proves the tag is publicly resolvable, not that a full `docker pull` works on your platform.
- Same rule as the rest: for your terminal and pipelines, not for agents to poll.

## Container or script?

The logic is one Bash script, `wait-ci.sh`; it needs only `gh` (2.107 or newer for events) and `jq`. On your own machine, running the script directly is the better shape: `gh` is already installed and logged in, and a container adds nothing. The image is for pipelines that have Docker but not `gh` (Woodpecker steps, for example) and pins a checked `gh` release. Both are the same code.

## Test

```bash
docker build -t tooling-wait-ci:dev wait-ci && wait-ci/smoke-test.sh tooling-wait-ci:dev
```

No network and no real token. `tests/gh` is a stub `gh` that plays GitHub from files: it returns pending then success, failure, a failing re-run, legacy statuses, a check that never finishes, no checks at all, a late-starting workflow and a failing API, with and without `gh event listen`. `tests/curl` plays the GHCR token and manifest endpoints for `release-check`: success, failed or cancelled run, missing image (404), private package (401, 403), refused registry token, and both timeouts, plus bad tags and that neither token reaches `curl`'s arguments. The test asserts exit codes `0`, `1`, `2` and `3`, the summary text, that the token never appears in output or in `gh`'s arguments, and that none is baked into the image. It takes about a minute because of real (short) waits.

`GH_VERSION` in the `Dockerfile` pins the `gh` release; the image build checks it against the release's published checksums.
