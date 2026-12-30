# linux-worker

A general-purpose Linux build and test image for the stateless claude-worker (the `linux-run` skill in `modem7/claude-config`). The worker runs each job in a throwaway container of this image, so the common tools are already there and nothing is installed per job.

Image: `ghcr.io/modem7/tooling-linux-worker`, for `linux/amd64` and `linux/arm64` under the same tag, from the first release after 0.3.0.

## Contents

Ubuntu 26.04 (tag set by `UBUNTU_VERSION`, bumped by Renovate) with:

`sh`, `bash`, `tar`, `xz`, `unzip`, `build-essential` (gcc, g++, make), `cmake`, `pkg-config`, `git`, `curl`, `ca-certificates`, `python3` with `pip`, `venv` and PyYAML, `uv` and `uvx`, `poppler-utils` (`pdftotext`, `pdftoppm`), `jq`, `shellcheck`, `bats`, `rsync`.

Recon and detection tools, for authorised checks only:

- Recon and non-destructive scans: `nmap`, `nikto`, `whatweb`, `sslscan`, `ffuf`, `wafw00f`, `dig`, `host`, `whois`.
- Vulnerability detection: `sqlmap`, `nuclei` (templates baked in at `/opt/nuclei-templates`). `/opt/nuclei-config` turns nuclei's update check off, so the pinned templates are what runs, and holds its default `.nuclei-ignore`, so `dos` and other excluded templates stay excluded.

Jobs have no raw sockets, so `NMAP_UNPRIVILEGED=1` is set and `nmap` uses connect scans; SYN scans and OS detection (`-sS`, `-O`) do not work. Run these tools only against targets you are authorised to test.

Left out on purpose: `openssh-client` and any Docker client (the worker holds no keys and a job must not reach the Docker socket), and Node.js (Ubuntu's is old and large; use a Node image for Node jobs).

## Run

It runs as root with `/work` as the working directory and no entrypoint, so the command is whatever you pass:

```bash
docker run --rm --cap-drop ALL --security-opt no-new-privileges \
  -v "$PWD:/work" ghcr.io/modem7/tooling-linux-worker make test
```

Root is deliberate. Under rootless Docker, root in the container is the unprivileged worker user on the host, and a different uid could not write the job directory. Run with `--cap-drop ALL` and `--security-opt no-new-privileges`, as the worker does; the image needs no capabilities.

## Use with linux-run

Published and public: `ghcr.io/modem7/tooling-linux-worker` (`:latest` and a `:<version>` tag, from `linux-worker-v<version>` tags). The worker holds no registry credentials, so the package must stay public. Prefer it over a bare `ubuntu:24.04` for jobs that build or test code:

```bash
LINUX_RUN_IMAGE=ghcr.io/modem7/tooling-linux-worker
# or per run, before the verb: linux-run --image ghcr.io/modem7/tooling-linux-worker exec ID -- COMMAND
```

Use a different image when a job needs a package this one lacks and cannot install it (jobs run with no capabilities, so `apt-get` does not work: `dpkg` fails on packages that need `chown`, such as `fontconfig-config`). Add the package here or in a sibling image instead. Use another image for Node.js.

## Test

```bash
docker build -t tooling-linux-worker:dev linux-worker && linux-worker/smoke-test.sh tooling-linux-worker:dev
```

The smoke test runs the image under the worker's flags and checks root with no capabilities, every tool, a `make` and a `cmake` build into the mounted directory, a venv, that `shellcheck` and `bats` accept good input and reject bad input, and (with `--network none`) that each recon tool answers its version flag, `whatweb`, `nikto` and `nmap` scan loopback and `nuclei` finds its templates. It needs no network.
