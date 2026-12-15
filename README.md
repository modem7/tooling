# tooling

[![ci](https://github.com/modem7/tooling/actions/workflows/ci.yml/badge.svg)](https://github.com/modem7/tooling/actions/workflows/ci.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

Small, self-contained tools and Docker images I use across my other projects. Each tool does one job, runs from a container, and needs nothing installed except Docker.

## Tools

| Tool | What it does | Image |
| --- | --- | --- |
| [md2pdf](md2pdf/) | Turns Markdown into PDF, with a theme that matches [cv-template](https://github.com/modem7/cv-template) | `ghcr.io/modem7/tooling-md2pdf` |

More will be added here as they appear.

## Adding a tool

Give each tool its own folder with a `README.md` covering what it is, how to run it and how to test it, then add a row to the table above. A tool that ships as an image has its own `Dockerfile` in that folder and a smoke test that CI runs.

## Licence

[MIT](LICENSE)
