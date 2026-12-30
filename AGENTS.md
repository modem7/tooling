# Agent notes

Collection of small, self-contained tools and Docker images. Each tool lives in its own folder with its own `README.md`; the root `README.md` is the index. Add a row there for every new tool (see "Adding a tool" below).

## md2pdf (`md2pdf/`)

- Pandoc to HTML, Chromium to PDF. One script, `md2pdf/md2pdf.py`; themes in `md2pdf/themes/`, pandoc template in `md2pdf/templates/`.
- Keep the CV theme visually in step with `modem7/cv-template` (Carlito, 10.5pt, navy `1F3864`, one column).
- A theme is a folder `md2pdf/themes/<name>/` (`theme.css`, optional `theme.json`, its own fonts and images). The default stays `default`. `wzd` follows the World Zombie Day house style: take only the look from `zombie-tracker`, never its private content.
- Chromium runs with JavaScript disabled on purpose; do not turn it on.
- Test: `docker build -t tooling:dev md2pdf && md2pdf/smoke-test.sh tooling:dev`.
- Never add personal data to `md2pdf/examples/`; every name and number there is fictional.

## pdfcheck (`pdfcheck/`)

- PDF layout checker: poppler plus Python on a slim base, no browser. One script, `pdfcheck/pdfcheck.py`; it only reads the PDFs.
- The heuristics are documented in its README with their limits; change the README when you change a heuristic.
- `pdfcheck/fixtures.py` writes the fictional test PDFs (stdlib only, Courier). Never test against real documents, and never commit a PDF made from personal data.
- Test: `docker build -t tooling-pdfcheck:dev pdfcheck && pdfcheck/smoke-test.sh tooling-pdfcheck:dev`.

## docs-lint (`docs-lint/`)

- Python standard library only; package in `docs-lint/docs_lint/`. Each check is a registered function (see its README), so new checks are a new module plus one import in `checks.py`.
- Read-only on the mounted repo. Freshness uses `git -c safe.directory=<repo>` for that repo only; never set it globally or to `*`.
- Test: `docker build -t tooling-docs-lint:dev docs-lint && docs-lint/smoke-test.sh tooling-docs-lint:dev`.
- `docs-lint/examples/` is fictional only. Never copy content from `homelab-docs` or another private repo into it.

## wait-ci (`wait-ci/`)

- Bash plus `gh` and `jq`. **Agents do not run it**: it is for the user's terminal and for pipelines. An agent polls its own PR with a bounded `Monitor` until-loop on `gh pr checks` (see "Workflows and YAML").
- Token from `GH_TOKEN` in the environment only: never a flag, never printed, never in the image or the tests.
- `release-check <tool>-v<version>` mode (same script): waits for the `release.yml` run of the tag, then checks `:<version>` and `:latest` pull anonymously from GHCR with `curl` (no `GH_TOKEN` sent, so a private package fails). Same rule: for the user's terminal and pipelines, never for agents to poll. The tag is validated against a strict regex before use; the registry token is passed to `curl` on stdin and never printed. The image keeps `curl` for this.
- Test: `docker build -t tooling-wait-ci:dev wait-ci && wait-ci/smoke-test.sh tooling-wait-ci:dev`. It uses the stubs `wait-ci/tests/gh` and `wait-ci/tests/curl` and needs no network or token; it takes about a minute.
## repo-check (`repo-check/`)

- Python plus PyYAML; the standard lives in `repo-check/rules.json`, not in code. When `modem7/DefaultRepo` changes, update that file and the fixtures in `repo-check/examples/`.
- Read-only on the mounted repo; git runs with `safe.directory` for that repo only, on the command line.
- Test: `docker build -t tooling-repo-check:dev repo-check && repo-check/smoke-test.sh tooling-repo-check:dev`.
- `repo-check/examples/` is fictional only. You may run the image against the private repos to see it work, but report counts only.

## diagram-render (`diagram-render/`)

- Python script `diagram-render/diagram_render.py` driving Playwright Chromium, same pinned setup as md2pdf. Mermaid comes from `package.json` and `package-lock.json` (Renovate bumps them; regenerate the lock with `npm install --package-lock-only --ignore-scripts`).
- JavaScript is ON only in the Mermaid context, which receives diagram text and nothing else. HTML and SVG inputs use a JS-off context; keep it that way. Network requests are blocked in every context; never add a CDN fetch.
- Output must stay deterministic: fixed ids, fonts and viewport. The smoke test renders twice and compares bytes.
- Test: `docker build -t tooling-diagram-render:dev diagram-render && diagram-render/smoke-test.sh tooling-diagram-render:dev`.
- `diagram-render/examples/` is fictional only.

## link-rot (`link-rot/`)

- Python standard library only; one script, `link-rot/link_rot.py`. External `http(s)` links only: relative links and anchors stay in `docs-lint`.
- The SSRF guard (resolve, refuse non-global addresses on every hop, connect to the vetted address) must stay. `--test-allow-addr` is for the smoke test only; never use it elsewhere or document it as a user option.
- Never send cookies or credentials, never read proxy variables, never write inside the mount (the cache is opt-in).
- The smoke test needs no external network: `link-rot/tests/server.py` runs in a container and the checks share its loopback. Test data is fictional (`127.0.0.1`, `.test`, `.invalid`, `example.com`).
- You may run the image read-only against private repos to see it work, with `--cache` and the default rate limit, and report counts only.
- Test: `docker build -t tooling-link-rot:dev link-rot && link-rot/smoke-test.sh tooling-link-rot:dev`.

## pin-check (`pin-check/`)

- Python standard library only; one script, `pin-check/pin_check.py`. Read-only on the mounted repo. The checks and their limits are in its README; change the README when you change a check.
- The network is optional: `tooling-images` runs only with `GH_TOKEN` set and no `--offline`. The token is never printed, passed as a flag or stored. Never run it against the real API in tests; the smoke test uses a fake server on localhost with a dummy token.
- Test: `docker build -t tooling-pin-check:dev pin-check && pin-check/smoke-test.sh tooling-pin-check:dev` (needs host `python3`).
- `pin-check/examples/` is fictional only. You may run the image against private repos to see it work, but report counts only.

## linux-worker (`linux-worker/`)

- Plain Ubuntu image with apt packages (including recon and detection tools) plus the `uv` and `nuclei` binaries copied from their official images and a pinned `nuclei-templates` release, no script. It is the default job image for the claude-worker in `modem7/claude-config` (`linux-run`); the tool list in its README is a promise to that skill, so change the README and tell that repo when you add or remove a tool.
- It is published for amd64 and arm64: `ci.yml` and `release.yml` build and smoke test it on a native runner of each, so anything added must exist for both. The published arm64 image is a separate QEMU build of the same Dockerfile, not the tested one.
- It runs as root on purpose (rootless Docker maps it to the worker user, and the job directory is not writable by another uid). Do not add a `USER`. Never add `openssh-client`, a Docker client or any credential.
- Jobs run with no capabilities, so `apt-get` cannot work at job time (`dpkg` fails on packages that `chown`). A package a job needs goes into the image; do not suggest loosening the worker's flags.
- The smoke test runs the image with `--cap-drop ALL --security-opt no-new-privileges` and must keep doing so.
- The recon checks (`tests/recon.sh`) run with `--network none`; keep them offline and never point a test at a real target.
- Test: `docker build -t tooling-linux-worker:dev linux-worker && linux-worker/smoke-test.sh tooling-linux-worker:dev`.

## linux-worker-browser (`linux-worker-browser/`)

- The `linux-worker` image plus Playwright Chromium headless shell and fonts, for worker jobs that print PDFs. `BASE` pins a released `linux-worker` tag; bump it when `linux-worker` is released (Renovate does).
- Keep `requirements.txt` equal to the Playwright pin in `modem7/cv` (`build.py`, `letter_pdf.py`). Runs as root with no capabilities, like the base; do not add a `USER`.
- Test: `docker build -t tooling-linux-worker-browser:dev linux-worker-browser && linux-worker-browser/smoke-test.sh tooling-linux-worker-browser:dev`.

## secrets-refresh (`secrets-refresh/`)

- Python standard library plus the `sops` binary; one script, `secrets-refresh/secrets_refresh.py`. One way: Infisical to the SOPS file.
- A secret value is never printed, logged, put on a command line or written to disk unencrypted. Do not repeat an HTTP body, `sops` output or exception text in an error.
- Never remove a name that only the SOPS file has, and never write a file with no changed value.
- Exit codes are a contract: 0 in lockstep, 1 out of lockstep, 2 could not tell.
- Tests use a fake Infisical on localhost, a throwaway age key and invented values. While working on this tool, never run it against a real project or SOPS file: use the tests.
- Test: `python3 -m unittest discover -s secrets-refresh/tests` (needs `sops` and `age-keygen`), and `docker build -t tooling-secrets-refresh:dev secrets-refresh && secrets-refresh/smoke-test.sh tooling-secrets-refresh:dev`.

## Repo

- Changes go through a pull request; the default branch is `master`.
- One monorepo, one Docker image per tool. Each tool folder has a `Dockerfile`, a `smoke-test.sh` that takes an image name, and a `README.md`; CI discovers tools by their `Dockerfile` and builds and tests each one.
- A version pinned in a Dockerfile `ARG <NAME>_VERSION` needs a `# renovate: datasource=... depName=...` comment on the line above; the custom manager in `renovate.json` reads it.
- Releases are per tool: a `<tool>-v<version>` tag (for example `md2pdf-v0.1.1`) builds `<tool>/` and publishes `ghcr.io/modem7/tooling-<tool>`. `v0.1.0` predates this and was published as `ghcr.io/modem7/tooling`. Ask before tagging.

## Adding a tool

1. Make a folder `<tool>/` with a `README.md`, a `Dockerfile` (non-root user), and a `smoke-test.sh` that takes the image name as its first argument. CI finds the tool by its `Dockerfile`, so `ci.yml` needs no edit.
2. The smoke test must prove both sides: clean input passes and deliberately bad input fails.
3. Add a row to the Tools table in the root `README.md`.
4. Build the image and run the smoke test locally with Docker before opening the PR.
5. After the PR merges, propose a `<tool>-v0.1.0` tag. Do not push it until asked.

## Test data

- Everything in examples, fixtures and tests is fictional: made-up names, documentation IP ranges (`192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`) and invented hostnames.
- Several tools are used on private repos (`homelab-docs`, `medical-record`) and on a real CV. You may run a finished image read-only against a local copy to see it work, but never copy their content, output or findings into this repo, a PR or an issue. Report counts only.

## Workflows and YAML

- Parse every workflow or YAML file you change with a YAML parser before opening the PR (`python3 -c "import yaml,sys; yaml.safe_load(open(sys.argv[1]))" FILE`). A plain scalar containing `: ` once made a workflow invalid, and GitHub only showed "workflow file issue".
- Pin actions by commit SHA with a version comment, as the existing workflows do.
- Poll CI yourself on every PR you open or are asked to merge, so the user never has to say a check has turned green: a `Monitor` until-loop on `gh pr checks` (about 20 s between reads, stop after about 20 minutes), not a chain of `sleep` calls. When nothing is failing or pending, merge if asked to, otherwise report green. Fix and push a failure you can read in the log. Do not turn on auto-merge, and merge only when asked.

## Tooling quirks

- A PreToolUse hook false-positives on `-f` in `gh workflow run -f ...` (it reads it as a forced checkout). Use `--raw-field` and keep it out of any command that also runs `git checkout`.
- Put commit messages and PR bodies in the scratchpad directory and pass them with `git commit -F` and `gh pr create --body-file`. No AI attribution lines or co-author trailers.
