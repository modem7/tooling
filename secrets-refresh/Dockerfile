# syntax=docker/dockerfile:1
ARG PYTHON_VERSION=3.13
# renovate: datasource=docker depName=ghcr.io/getsops/sops
ARG SOPS_VERSION=v3.13.3-alpine

FROM ghcr.io/getsops/sops:${SOPS_VERSION} AS sops

FROM python:${PYTHON_VERSION}-slim-trixie

LABEL org.opencontainers.image.title="tooling-secrets-refresh" \
      org.opencontainers.image.description="Copies Infisical secrets into a SOPS dotenv file, and fails when they differ" \
      org.opencontainers.image.source="https://github.com/modem7/tooling" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp

COPY --from=sops /usr/local/bin/sops /usr/local/bin/sops
COPY secrets_refresh.py /opt/secrets-refresh/secrets_refresh.py
RUN printf '#!/bin/sh\nexec python3 /opt/secrets-refresh/secrets_refresh.py "$@"\n' > /usr/local/bin/secrets-refresh \
 && chmod 0755 /usr/local/bin/secrets-refresh

RUN useradd --uid 1000 --create-home --home-dir /home/refresh refresh
USER 1000:1000
WORKDIR /work

ENTRYPOINT ["secrets-refresh"]
