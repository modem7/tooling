# syntax=docker/dockerfile:1
ARG PYTHON_VERSION=3.13
FROM python:${PYTHON_VERSION}-slim-trixie

LABEL org.opencontainers.image.title="tooling-pdfcheck" \
      org.opencontainers.image.description="PDF layout checker: page count, widows, orphans, stranded headings, near-empty pages" \
      org.opencontainers.image.source="https://github.com/modem7/tooling" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp

RUN apt-get update \
 && apt-get install -y --no-install-recommends poppler-utils \
 && rm -rf /var/lib/apt/lists/*

COPY pdfcheck.py /usr/local/bin/pdfcheck
# The generator for the smoke test's fictional PDFs; it has no other use.
COPY fixtures.py /opt/pdfcheck/fixtures.py
RUN chmod 0755 /usr/local/bin/pdfcheck

RUN useradd --uid 1000 --create-home --home-dir /home/doc doc
USER 1000:1000
WORKDIR /work

ENTRYPOINT ["pdfcheck"]
CMD ["--help"]
