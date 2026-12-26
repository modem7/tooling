# syntax=docker/dockerfile:1
ARG UBUNTU_VERSION=26.04
ARG NUCLEI_VERSION=v3.11.1
FROM projectdiscovery/nuclei:${NUCLEI_VERSION} AS nuclei

FROM ubuntu:${UBUNTU_VERSION}

LABEL org.opencontainers.image.title="tooling-linux-worker" \
      org.opencontainers.image.description="General-purpose Linux build and test image for the stateless claude-worker" \
      org.opencontainers.image.source="https://github.com/modem7/tooling" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    UV_LINK_MODE=copy \
    NMAP_UNPRIVILEGED=1 \
    NUCLEI_TEMPLATES_DIR=/opt/nuclei-templates \
    NUCLEI_CONFIG_DIR=/opt/nuclei-config \
    HOME=/tmp

# No openssh-client and no docker client on purpose: the worker holds no keys
# and the job must not reach the Docker socket. Jobs run with no capabilities, so
# apt-get cannot work at job time: every package a job needs is baked in here.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      bash bats build-essential ca-certificates cmake curl git jq make pkg-config \
      poppler-utils python3 python3-pip python3-venv python3-yaml rsync shellcheck \
      tar unzip xz-utils \
      bind9-dnsutils bind9-host ffuf nikto nmap sqlmap sslscan wafw00f whatweb whois \
 && rm -rf /var/lib/apt/lists/*

# Ubuntu's whatweb puts its libraries on the Ruby load path, but the script still
# looks for them beside itself in lib/ and will not start.
RUN sed -i "s#require_relative 'lib/#require '#" /usr/bin/whatweb

# uv runs PEP 723 scripts (`uv run --script`) with their inline dependencies.
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /usr/local/bin/

# Recon and detection tools for authorised checks. Jobs have no raw sockets, so
# NMAP_UNPRIVILEGED (above) makes nmap use connect scans although it is root.
# nuclei is not packaged by Ubuntu; its templates are baked in so that a job
# does not download them. nuclei reads its default exclusions (dos and other
# intrusive templates) only from its config dir, so .nuclei-ignore is copied there.
COPY --from=nuclei /usr/local/bin/nuclei /usr/local/bin/nuclei
# renovate: datasource=github-releases depName=projectdiscovery/nuclei-templates
ARG NUCLEI_TEMPLATES_VERSION=v10.5.4
RUN mkdir -p "$NUCLEI_TEMPLATES_DIR" "$NUCLEI_CONFIG_DIR" \
 && curl -fsSL "https://github.com/projectdiscovery/nuclei-templates/archive/refs/tags/${NUCLEI_TEMPLATES_VERSION}.tar.gz" \
    | tar -xz --strip-components=1 -C "$NUCLEI_TEMPLATES_DIR" \
 && cp "$NUCLEI_TEMPLATES_DIR/.nuclei-ignore" "$NUCLEI_CONFIG_DIR/" \
 && echo "disable-update-check: true" > "$NUCLEI_CONFIG_DIR/config.yaml"

# Runs as root on purpose. The worker starts it under rootless Docker with
# --cap-drop ALL and no-new-privileges, and root in the container is the
# unprivileged worker user on the host. A different uid here could not write the
# job directory mounted at /work.
WORKDIR /work
CMD ["bash"]
