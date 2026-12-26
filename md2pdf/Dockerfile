# syntax=docker/dockerfile:1
ARG PYTHON_VERSION=3.13
FROM python:${PYTHON_VERSION}-slim-trixie

LABEL org.opencontainers.image.title="tooling" \
      org.opencontainers.image.description="Markdown to PDF: pandoc renders HTML, Chromium prints the PDF" \
      org.opencontainers.image.source="https://github.com/modem7/tooling" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"

ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    MD2PDF_HOME=/opt/md2pdf

COPY requirements.txt /tmp/requirements.txt

# Carlito is the metric-compatible Calibri; the CV template uses it.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libatomic1 pandoc poppler-utils fonts-crosextra-carlito fonts-liberation fonts-noto-color-emoji \
 && pip install --no-cache-dir -r /tmp/requirements.txt \
 && playwright install --with-deps chromium-headless-shell \
 && chmod -R a+rX /ms-playwright \
 && rm -rf /var/lib/apt/lists/* /tmp/requirements.txt

COPY md2pdf.py /usr/local/bin/md2pdf
COPY themes /opt/md2pdf/themes
COPY templates /opt/md2pdf/templates
RUN chmod 0755 /usr/local/bin/md2pdf

RUN useradd --uid 1000 --create-home --home-dir /home/doc doc
USER 1000:1000
WORKDIR /work

ENTRYPOINT ["md2pdf"]
CMD ["--help"]
