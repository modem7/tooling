# tooling

[![ci](https://github.com/modem7/tooling/actions/workflows/ci.yml/badge.svg)](https://github.com/modem7/tooling/actions/workflows/ci.yml)
[![licence: AGPL-3.0](https://img.shields.io/badge/licence-AGPL--3.0-blue.svg)](LICENSE)
[![Built with Claude](https://img.shields.io/badge/built%20with-Claude-D97757?logo=claude&logoColor=white)](https://claude.com/claude-code)

Small, self-contained tools and Docker images I use across my other projects. Each tool does one job, runs from a container, and needs nothing installed except Docker.

## AI assistance

A lot of the tooling in this repo is vibe coded: written with [Claude Code](https://claude.com/claude-code) from my prompts, with me steering and reviewing rather than writing every line by hand. Each tool has a smoke test that CI runs, but treat the code accordingly: read it before you trust it with anything important, and check the output of any tool you rely on.

## Tools

| Tool | What it does | Image |
| --- | --- | --- |
| [md2pdf](md2pdf/) | Turns Markdown into PDF, with selectable themes: plain, a [cv-template](https://github.com/modem7/cv-template) CV look and the World Zombie Day: London house style | `ghcr.io/modem7/tooling-md2pdf` |
| [pdfcheck](pdfcheck/) | Checks a finished PDF's layout: page limit, widows, orphans, stranded headings, near-empty pages | `ghcr.io/modem7/tooling-pdfcheck` |
| [cv-lint](cv-lint/) | Checks CVs, cover letters and other prose Markdown for em dashes, inconsistent full stops, untagged bullets and similar | `ghcr.io/modem7/tooling-cv-lint` |
| [docs-lint](docs-lint/) | Read-only Markdown checks: relative links and anchors, empty files, public IPs, MACs, stale files | `ghcr.io/modem7/tooling-docs-lint` |
| [diagram-render](diagram-render/) | Renders Mermaid (also from Markdown), HTML and SVG diagrams to SVG and PNG, offline, with a `--check` mode for CI | `ghcr.io/modem7/tooling-diagram-render` |
| [wait-ci](wait-ci/) | Waits for a GitHub PR's or commit's checks to finish; exit 0 passed, 1 failed, 3 timeout; `release-check` verifies a tag's release run and anonymous GHCR pull. For your terminal and pipelines, not for agents | `ghcr.io/modem7/tooling-wait-ci` |
| [repo-check](repo-check/) | Read-only check of a repo against the `DefaultRepo` baseline: starter files, `settings.yml`, `.gitignore`, licence year, Renovate preset | `ghcr.io/modem7/tooling-repo-check` |
| [link-rot](link-rot/) | Finds dead and moved external links in Markdown files: redirects, unverifiable links, SSRF guard, result cache. The external half of `docs-lint` | `ghcr.io/modem7/tooling-link-rot` |
| [pin-check](pin-check/) | Read-only check for unpinned, outdated or inconsistent version pins Renovate misses: actions without a SHA, `latest` images, stale `tooling-*` images, `pip`/`npm` installs without a version | `ghcr.io/modem7/tooling-pin-check` |
| [secrets-refresh](secrets-refresh/) | Copies Infisical secrets into a SOPS dotenv fallback file, one way, and fails when the two are out of lockstep | `ghcr.io/modem7/tooling-secrets-refresh` |
| [linux-worker](linux-worker/) | General-purpose Linux build and test image for the stateless claude-worker: build tools, cmake, git, python3 with PyYAML, uv, poppler-utils, jq, shellcheck, bats, recon and detection tools (nmap, nuclei, sqlmap and others); runs as root under `--cap-drop ALL` | `ghcr.io/modem7/tooling-linux-worker` |
| [linux-worker-browser](linux-worker-browser/) | linux-worker plus Playwright Chromium headless shell and fonts, for worker jobs that print PDFs | `ghcr.io/modem7/tooling-linux-worker-browser` |

More will be added here as they appear.

## Adding a tool

Give each tool its own folder with a `README.md` covering what it is, how to run it and how to test it, then add a row to the table above. A tool that ships as an image has its own `Dockerfile` and a `smoke-test.sh` (taking the image name) in that folder; CI finds it by the `Dockerfile` and builds and tests it. Release it with a `<tool>-v<version>` tag, which publishes `ghcr.io/modem7/tooling-<tool>`.

## Licence

[AGPL-3.0-or-later](LICENSE), with attribution terms in [NOTICE](NOTICE). Versions released before the change remain available under MIT.
