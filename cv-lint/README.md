# cv-lint

Checks the writing in CVs, cover letters and other prose Markdown. It reports em dashes, inconsistent full stops in bullets, empty and untagged bullets, double spaces, repeated words, trailing whitespace and unfilled `{{placeholders}}`. It also reads a [cv-template](https://github.com/modem7/cv-template) `cv.yaml` directly. It never changes the files it checks, so mount them read-only if you like. Nothing to install except Docker.

## Quick start

```bash
docker run --rm -v "$PWD:/work:ro" ghcr.io/modem7/tooling-cv-lint:latest cv.md cover-letter.md
```

Output is one line per finding, then a summary on stderr:

```text
cv.md:12: warning: em dash; use a comma, colon, brackets or a new sentence [dash]
cv.md:15: warning: lacks a full stop, unlike most bullets [full-stops]
cv-lint: 0 error(s), 2 warning(s) in 1 file(s)
```

The container runs as user 1000 and only reads `/work`.

## Usage

```text
cv-lint [options] FILE [FILE ...]
```

Files ending `.yaml` or `.yml` are read as cv-template YAML; everything else is Markdown.

| Option | Meaning |
| --- | --- |
| `--select IDS` | Run only these checks (comma separated) |
| `--ignore IDS` | Skip these checks |
| `--strict` | Treat warnings as errors |
| `--stops-scope list\|file` | Compare full stops within each list (default) or across the whole file |
| `--allow-repeat WORD` | A word that may repeat, such as `had had` (repeatable; `had` and `that` are always allowed) |
| `--json` | Print findings as JSON on stdout |
| `--config FILE` / `--no-config` | Use a TOML config file, or ignore `.cv-lint.toml` |
| `--list-checks` | List the checks and their defaults |

Exit status: `0` when clean (warnings alone do not fail unless `--strict`), `1` when any error is found (or any warning under `--strict`), `2` for a usage or read error.

## Checks

| Id | Level | Default | Finds |
| --- | --- | --- | --- |
| `dash` | warning | on | Em dashes, ` -- `, and en dashes used as punctuation. En dashes in ranges (`2019–2022`, `2019 - Present` style) are fine |
| `full-stops` | warning | on | Bullets that end with a full stop when most in the list do not, or the reverse. On a tie the first bullet sets the style. Bullets ending in `:` are skipped |
| `empty-bullet` | error | on | A bullet marker with no text (YAML: a bullet with no `text`) |
| `untagged-bullet` | warning | YAML only | Bullets without tags. YAML uses the cv-template `tags: [a, b]` key. Markdown has no tags of its own, so this is opt-in with `--select` and reads a trailing `<!-- tags: a, b -->` comment |
| `double-space` | warning | on | Two or more spaces between words. Table rows, code and URLs are skipped |
| `repeated-word` | warning | on | `the the`, ignoring case |
| `trailing-whitespace` | warning | on | Spaces or tabs at the end of a line. Exactly two spaces before more text is a Markdown line break and is allowed |
| `placeholder` | error | on | `{{like this}}` left in a letter |

Code blocks, inline code, front matter, URLs and HTML comments are never checked for prose problems.

### YAML mode

For a cv-template `cv.yaml`, bullets are the items under any `bullets:` key, plus each project's `text`. Full stops are compared across the whole file, as cv-template does. Findings carry the line of the bullet text.

## Config

`.cv-lint.toml` in the working folder (or `--config`) sets the same options; command-line flags win.

```toml
ignore = ["double-space"]
strict = true
stops-scope = "file"
allow-repeats = ["very"]
```

`select` takes a list of check ids too.

## Test

```bash
docker build -t tooling-cv-lint:dev cv-lint && cv-lint/smoke-test.sh tooling-cv-lint:dev
```

The smoke test lints the fictional files in `examples/`: the `clean-*` ones must pass under `--strict` and each `bad-*` one must fail with the expected check. Every name in `examples/` is invented.
