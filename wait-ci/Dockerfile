# syntax=docker/dockerfile:1
ARG DEBIAN_VERSION=trixie-slim
FROM debian:${DEBIAN_VERSION}

LABEL org.opencontainers.image.title="tooling-wait-ci" \
      org.opencontainers.image.description="Wait for the checks of a GitHub PR or commit to finish" \
      org.opencontainers.image.source="https://github.com/modem7/tooling" \
      org.opencontainers.image.licenses="MIT"

# gh is installed from the release, checked against its published checksums.
# Debian's own gh is too old for `gh event listen`.
ARG GH_VERSION=2.107.0
ARG TARGETARCH
RUN apt-get update \
 && apt-get install -y --no-install-recommends bash ca-certificates curl jq \
 && rm -rf /var/lib/apt/lists/* \
 && arch="${TARGETARCH:-$(dpkg --print-architecture)}" \
 && f="gh_${GH_VERSION}_linux_${arch}.tar.gz" \
 && base="https://github.com/cli/cli/releases/download/v${GH_VERSION}" \
 && cd /tmp \
 && curl -fsSLO "$base/$f" -O "$base/gh_${GH_VERSION}_checksums.txt" \
 && grep " $f\$" "gh_${GH_VERSION}_checksums.txt" | sha256sum -c - \
 && tar -xzf "$f" \
 && install -m 0755 "gh_${GH_VERSION}_linux_${arch}/bin/gh" /usr/local/bin/gh \
 && rm -rf /tmp/gh_* \
 && apt-get purge -y --auto-remove curl

COPY wait-ci.sh /usr/local/bin/wait-ci
RUN chmod 0755 /usr/local/bin/wait-ci

# No token is baked in: pass GH_TOKEN at run time.
ENV HOME=/tmp GH_PROMPT_DISABLED=1 GH_NO_UPDATE_NOTIFIER=1
RUN useradd --uid 1000 --create-home --home-dir /home/ci ci
USER 1000:1000
WORKDIR /tmp

ENTRYPOINT ["wait-ci"]
