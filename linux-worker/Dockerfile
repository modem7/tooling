# syntax=docker/dockerfile:1
ARG UBUNTU_VERSION=24.04
FROM ubuntu:${UBUNTU_VERSION}

LABEL org.opencontainers.image.title="tooling-linux-worker" \
      org.opencontainers.image.description="General-purpose Linux build and test image for the stateless claude-worker" \
      org.opencontainers.image.source="https://github.com/modem7/tooling" \
      org.opencontainers.image.licenses="MIT"

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/tmp

# No openssh-client and no docker client on purpose: the worker holds no keys
# and the job must not reach the Docker socket.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      bash bats build-essential ca-certificates cmake curl git jq make pkg-config \
      python3 python3-pip python3-venv rsync shellcheck tar unzip xz-utils \
 && rm -rf /var/lib/apt/lists/*

# Runs as root on purpose. The worker starts it under rootless Docker with
# --cap-drop ALL and no-new-privileges, and root in the container is the
# unprivileged worker user on the host. A different uid here could not write the
# job directory mounted at /work.
WORKDIR /work
CMD ["bash"]
