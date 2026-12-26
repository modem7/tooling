# syntax=docker/dockerfile:1
ARG PYTHON_VERSION=3.13
FROM python:${PYTHON_VERSION}-slim-trixie

LABEL org.opencontainers.image.title="tooling-pin-check" \
      org.opencontainers.image.description="Reports outdated, unpinned and inconsistent version pins that Renovate does not see" \
      org.opencontainers.image.source="https://github.com/modem7/tooling" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp

COPY pin_check.py /opt/pin-check/pin_check.py
RUN printf '#!/bin/sh\nexec python3 /opt/pin-check/pin_check.py "$@"\n' > /usr/local/bin/pin-check \
 && chmod 0755 /usr/local/bin/pin-check

RUN useradd --uid 1000 --create-home --home-dir /home/pin pin
USER 1000:1000
WORKDIR /work

ENTRYPOINT ["pin-check"]
