# syntax=docker/dockerfile:1
# Built on the linux-worker image. Pass --build-arg BASE=... to test a local base.
ARG BASE=ghcr.io/modem7/tooling-linux-worker:0.3.0
FROM ${BASE}

LABEL org.opencontainers.image.title="tooling-linux-worker-browser" \
      org.opencontainers.image.description="linux-worker plus Playwright Chromium headless shell and fonts, for jobs that print PDFs" \
      org.opencontainers.image.source="https://github.com/modem7/tooling" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"

ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

COPY requirements.txt /tmp/requirements.txt

# Playwright lives in its own venv; scripts bring their own copy through `uv run --script`.
# The browser build must match the Playwright version those scripts pin; when it does
# not, they fall back to ~/.cache/ms-playwright, which is linked to the same folder.
# Carlito is the metric-compatible Calibri that the CV template uses.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      fonts-crosextra-carlito fonts-liberation fonts-noto-color-emoji libatomic1 \
 && python3 -m venv /opt/playwright \
 && /opt/playwright/bin/pip install --no-cache-dir -r /tmp/requirements.txt \
 && /opt/playwright/bin/playwright install --with-deps chromium-headless-shell \
 && chmod -R a+rX /ms-playwright \
 && mkdir -p /tmp/.cache && ln -s /ms-playwright /tmp/.cache/ms-playwright \
 && rm -rf /var/lib/apt/lists/* /tmp/requirements.txt

# Runs as root with no capabilities, like the base image. Playwright launches Chromium
# with --no-sandbox by default, which is what the worker's containers need.
