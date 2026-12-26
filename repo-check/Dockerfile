# syntax=docker/dockerfile:1
ARG PYTHON_VERSION=3.13
FROM python:${PYTHON_VERSION}-slim-trixie

LABEL org.opencontainers.image.title="tooling-repo-check" \
      org.opencontainers.image.description="Read-only check of a repo against the modem7/DefaultRepo baseline" \
      org.opencontainers.image.source="https://github.com/modem7/tooling" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp

# git is only used read-only, for the line-ending check.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
 && rm /tmp/requirements.txt

COPY repo_check.py rules.json /opt/repo-check/
RUN printf '#!/bin/sh\nexec python3 /opt/repo-check/repo_check.py "$@"\n' > /usr/local/bin/repo-check \
 && chmod 0755 /usr/local/bin/repo-check

RUN useradd --uid 1000 --create-home --home-dir /home/doc doc
USER 1000:1000
WORKDIR /work

ENTRYPOINT ["repo-check"]
