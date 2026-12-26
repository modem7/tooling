# syntax=docker/dockerfile:1
ARG PYTHON_VERSION=3.13
FROM python:${PYTHON_VERSION}-slim-trixie

LABEL org.opencontainers.image.title="tooling-link-rot" \
      org.opencontainers.image.description="Finds dead and moved external links in Markdown files" \
      org.opencontainers.image.source="https://github.com/modem7/tooling" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp

COPY link_rot.py /opt/link-rot/link_rot.py
RUN printf '#!/bin/sh\nexec python3 /opt/link-rot/link_rot.py "$@"\n' > /usr/local/bin/link-rot \
 && chmod 0755 /usr/local/bin/link-rot

# /cache is an optional volume for --cache; the repo is mounted at /work.
RUN useradd --uid 1000 --create-home --home-dir /home/linkrot linkrot \
 && mkdir /cache && chown 1000:1000 /cache
USER 1000:1000
WORKDIR /work

ENTRYPOINT ["link-rot"]
