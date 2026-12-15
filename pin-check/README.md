# pin-check

Read-only check for version pins that are outdated, unpinned or inconsistent, with the focus on pins that Renovate does not see. Renovate (`github>modem7/renovate-config`) already bumps manifests, Dockerfile `FROM` tags and the versions of GitHub Actions; it does not look at a `TOOLING_IMAGE: ghcr.io/modem7/tooling-md2pdf:0.1.1` env value, a `playwright==x` pin repeated in several files, or a `pip install pkg` buried in a `run:` step. This tool reports those.

Image: `ghcr.io/modem7/tooling-pin-check`

## Run

Mount the repo read-only at `/work`:

```bash
docker run --rm -v "$PWD:/work:ro" ghcr.io/modem7/tooling-pin-check
docker run --rm -v "$PWD:/work:ro" ghcr.io/modem7/tooling-pin-check --offline --json
docker run --rm -e GH_TOKEN -v "$PWD:/work:ro" ghcr.io/modem7/tooling-pin-check --check tooling-images
```

Findings print as `file:line: [check] message`. Exit status: `0` clean, `1` findings, `2` usage error or a failed network lookup.

```text
pin-check [options] [DIR]        (DIR defaults to the current directory, /work in the image)
```

| Option | Meaning |
| --- | --- |
| `--check a,b` / `--skip a,b` | Run only these checks / leave these out. Default: all five. |
| `--offline` | Never touch the network. Skips `tooling-images`. |
| `--json` | `{"ok", "findings": [{file, line, check, message}], "skipped": [...], "error"}` instead of text. |
| `--exclude GLOB` | Skip matching files (repeatable; matched against the relative path and the file name). |
| `--ignore-file FILE` | Ignore file; default `<DIR>/.pin-check-ignore`. |
| `--require-digest` | `images` also demands an `@sha256:` digest. |
| `--tooling-repo`, `--api-url` | Where release tags come from (default `modem7/tooling` on `https://api.github.com`; the URL is for tests). |

## Checks

| Check | Reports |
| --- | --- |
| `actions` | A `uses:` in `.github/**/*.yml` that is not pinned to a full 40-character commit SHA, or is pinned but has no `# vX.Y.Z` comment after it. Local (`./`) and `docker://` uses are skipped. |
| `images` | An image with no tag or `:latest` in a Dockerfile `FROM` (build stages and `scratch` are skipped), a YAML `image:` key, a YAML `UPPER_CASE: registry/name[:tag]` env value, or the image argument of `docker run` in YAML, shell or Dockerfile lines. With `--require-digest`, also an image without `@sha256:`. References containing `$` or `${{ }}` are not judged. A variable inside the tag (`python:${PYTHON_VERSION}-slim`) counts as a tag. |
| `tooling-images` | A `ghcr.io/modem7/tooling-<tool>:<version>` reference anywhere in a scanned file that is behind the newest `<tool>-v<version>` tag of `modem7/tooling`, or names a version that was never released. Needs `GH_TOKEN` in the environment and no `--offline`; otherwise it is skipped with a message on stderr (not a failure). The token goes only in the `Authorization` header to the API URL and is never printed. A failed lookup exits `2`. |
| `consistency` | The same package pinned to different versions in different files of the one repo: pip-style `name==version` (requirements files, Dockerfiles, YAML, shell, TOML, and PEP 723 `# dependencies = [...]` comments in `.py` files) and npm-style `name@version` on lines that mention `npm`, `npx`, `pnpm`, `yarn` or `bun`. Names are compared case- and `-`/`_`-insensitively. Each differing location gets a finding naming the others. |
| `installs` | `pip install` (also `python -m pip`, `uv pip`, `uv tool install`) of a package without `==`, and `npm`/`pnpm`/`yarn`/`bun install|i|add` of a package without `@version` or with `@latest`/`@next`, in Dockerfile `RUN` lines, YAML and shell. Installs from a file (`-r`, `-c`, `-e`), a path, a URL or a variable are left alone, as is a bare `npm install` / `npm ci`. |

Files scanned: Dockerfiles, `*.yml`/`*.yaml`, `*.sh`, `*.py` (comment lines only), `*.toml`, `requirements*.txt` and `Makefile`. Markdown is not scanned, so examples in docs do not trigger anything. `.git`, `node_modules`, virtualenvs, symlinks and files over 1 MB are skipped.

## Ignoring a finding

Three ways, all documented here because a pin that is deliberate should say so:

- **Inline marker.** `# pin-check: ignore` on the same line as the statement (any physical line of a `\` continuation) or alone on the line above silences every check for it. `# pin-check: ignore=installs,images` limits it to those checks.
- **Ignore file.** `.pin-check-ignore` in the scanned directory, one rule per line: a glob (matched against the relative path and the file name), then optionally comma-separated checks. `#` starts a comment.

  ```text
  legacy/*.sh installs
  .github/workflows/release.yml
  ```
- **`--exclude GLOB`** on the command line.

## Limits

- It reads text, not syntax. A `pip install` inside a heredoc, a multi-line `run:` that builds the command in a variable, or a version assembled from variables is not seen or not judged.
- `consistency` compares files within the one mounted repo only, not across repos. `playwright` pinned in `cv` and in `cv-template` is checked by running the tool in each and comparing, not by one run.
- The `images` check does not follow `ARG` defaults and does not check digests unless asked; `FROM` tags and digests in Dockerfiles are Renovate's job. Registries other than the plain `host/name[:tag]` shape are not recognised in env values.
- `package.json` and lock files are not read; `npm ci` and `pip install -r` are trusted.
- `tooling-images` compares numeric versions only and ignores tags such as `0.1.1-slim` or `latest` (the `images` check handles `latest`).
- Release tags are read from the first 1000 tags of the tooling repo.

## Test

`smoke-test.sh` needs Docker and `python3` on the host (a fake GitHub API on localhost); it needs no network and no token. A clean tree passes; each bad tree fails with its `file:line` message; the network check runs against the fake API with both an up-to-date and an outdated pin, an unreleased version and an unreachable API.

```bash
docker build -t tooling-pin-check:dev pin-check && pin-check/smoke-test.sh tooling-pin-check:dev
```

Everything in `examples/` is fictional (made-up versions and hosts under `example.test`). The only real name is `ghcr.io/modem7/tooling-md2pdf`, with invented versions, in `examples/tooling-pin/`.
