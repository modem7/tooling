# syntax=docker/dockerfile:1
ARG PYTHON_VERSION=3.13
FROM python:${PYTHON_VERSION}-slim-trixie

LABEL org.opencontainers.image.title="tooling-docs-lint" \
      org.opencontainers.image.description="Markdown checks: links, anchors, empty files, public IPs, MACs, stale files" \
      org.opencontainers.image.source="https://github.com/modem7/tooling" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/opt/docs-lint \
    HOME=/tmp

# git is only used read-only, for the freshness check.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*

COPY docs_lint /opt/docs-lint/docs_lint
RUN printf '#!/bin/sh\nexec python3 -m docs_lint "$@"\n' > /usr/local/bin/docs-lint \
 && chmod 0755 /usr/local/bin/docs-lint

RUN useradd --uid 1000 --create-home --home-dir /home/doc doc
USER 1000:1000
WORKDIR /work

ENTRYPOINT ["docs-lint"]
