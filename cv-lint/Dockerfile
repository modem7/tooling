# syntax=docker/dockerfile:1
ARG PYTHON_VERSION=3.13
FROM python:${PYTHON_VERSION}-slim-trixie

LABEL org.opencontainers.image.title="tooling-cv-lint" \
      org.opencontainers.image.description="Writing checks for CVs, cover letters and other prose Markdown" \
      org.opencontainers.image.source="https://github.com/modem7/tooling" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
 && rm /tmp/requirements.txt

COPY cv_lint.py /usr/local/bin/cv-lint
RUN chmod 0755 /usr/local/bin/cv-lint

RUN useradd --uid 1000 --create-home --home-dir /home/doc doc
USER 1000:1000
WORKDIR /work

ENTRYPOINT ["cv-lint"]
CMD ["--help"]
