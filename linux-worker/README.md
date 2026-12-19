# linux-worker

A general-purpose Linux build and test image for the stateless claude-worker (the `linux-run` skill in `modem7/claude-config`). The worker runs each job in a throwaway container of this image, so the common tools are already there and nothing is installed per job.

Image: `ghcr.io/modem7/tooling-linux-worker`

## Contents

Ubuntu 24.04 (tag set by `UBUNTU_VERSION`, bumped by Renovate) with:

`sh`, `bash`, `tar`, `xz`, `unzip`, `build-essential` (gcc, g++, make), `cmake`, `pkg-config`, `git`, `curl`, `ca-certificates`, `python3` with `pip` and `venv`, `jq`, `shellcheck`, `bats`, `rsync`.

Left out on purpose: `openssh-client` and any Docker client (the worker holds no keys and a job must not reach the Docker socket), and Node.js (Ubuntu's is old and large; use a Node image for Node jobs).

## Run

It runs as root with `/work` as the working directory and no entrypoint, so the command is whatever you pass:

```bash
docker run --rm --cap-drop ALL --security-opt no-new-privileges \
  -v "$PWD:/work" ghcr.io/modem7/tooling-linux-worker make test
```

Root is deliberate. Under rootless Docker, root in the container is the unprivileged worker user on the host, and a different uid could not write the job directory. Run with `--cap-drop ALL` and `--security-opt no-new-privileges`, as the worker does; the image needs no capabilities.

## Use with linux-run

```bash
LINUX_RUN_IMAGE=ghcr.io/modem7/tooling-linux-worker
```

The package must be public on GHCR for a worker that holds no credentials to pull it.

## Test

```bash
docker build -t tooling-linux-worker:dev linux-worker && linux-worker/smoke-test.sh tooling-linux-worker:dev
```

The smoke test runs the image under the worker's flags and checks root with no capabilities, every tool, a `make` and a `cmake` build into the mounted directory, a venv, and that `shellcheck` and `bats` accept good input and reject bad input. It needs no network.
