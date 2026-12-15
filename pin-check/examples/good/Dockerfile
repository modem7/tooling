FROM python:3.13-slim AS base
FROM base
ARG TOOL_VERSION=1.0.0
COPY requirements.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
 && pip install --no-cache-dir widgetlib==1.2.3
