# syntax=docker/dockerfile:1
ARG UBUNTU_VERSION=26.04
FROM ubuntu:${UBUNTU_VERSION}

LABEL org.opencontainers.image.title="tooling-linux-worker" \
      org.opencontainers.image.description="General-purpose Linux build and test image for the stateless claude-worker" \
      org.opencontainers.image.source="https://github.com/modem7/tooling" \
      org.opencontainers.image.licenses="MIT"

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_LINK_MODE=copy \
    HOME=/tmp

# No openssh-client and no docker client on purpose: the worker holds no keys
# and the job must not reach the Docker socket. Jobs run with no capabilities, so
# apt-get cannot work at job time: every package a job needs is baked in here.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      bash bats build-essential ca-certificates cmake curl git jq make pkg-config \
      poppler-utils python3 python3-pip python3-venv python3-yaml rsync shellcheck \
      tar unzip xz-utils \
 && rm -rf /var/lib/apt/lists/*

# uv runs PEP 723 scripts (`uv run --script`) with their inline dependencies.
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /usr/local/bin/

# Runs as root on purpose. The worker starts it under rootless Docker with
# --cap-drop ALL and no-new-privileges, and root in the container is the
# unprivileged worker user on the host. A different uid here could not write the
# job directory mounted at /work.
WORKDIR /work
CMD ["bash"]
