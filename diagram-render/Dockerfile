# syntax=docker/dockerfile:1
ARG NODE_VERSION=22
ARG PYTHON_VERSION=3.13

# Stage 1: fetch the pinned Mermaid bundle (package.json + lock file), so nothing
# is downloaded when a diagram is rendered.
FROM node:${NODE_VERSION}-slim AS mermaid
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund

FROM python:${PYTHON_VERSION}-slim-trixie

LABEL org.opencontainers.image.title="tooling-diagram-render" \
      org.opencontainers.image.description="Render Mermaid, HTML and SVG diagrams to SVG and PNG with headless Chromium, offline" \
      org.opencontainers.image.source="https://github.com/modem7/tooling" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"

ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp \
    DIAGRAM_RENDER_HOME=/opt/diagram-render

COPY requirements.txt /tmp/requirements.txt

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libatomic1 fonts-liberation fonts-noto-color-emoji \
 && pip install --no-cache-dir -r /tmp/requirements.txt \
 && playwright install --with-deps chromium-headless-shell \
 && chmod -R a+rX /ms-playwright \
 && rm -rf /var/lib/apt/lists/* /tmp/requirements.txt

COPY --from=mermaid /build/node_modules/mermaid/dist/mermaid.min.js /opt/diagram-render/mermaid.min.js
COPY diagram_render.py /usr/local/bin/diagram-render
RUN chmod 0755 /usr/local/bin/diagram-render \
 && chmod -R a+rX /opt/diagram-render

RUN useradd --uid 1000 --create-home --home-dir /home/doc doc
USER 1000:1000
WORKDIR /work

ENTRYPOINT ["diagram-render"]
CMD ["--help"]
