#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)

# Build checks for the image: usage linux-worker/smoke-test.sh [image]
# Runs the image the way the claude-worker does: --cap-drop ALL, no-new-privileges.
set -euo pipefail

image="${1:-tooling-linux-worker:dev}"
here="$(cd "$(dirname "$0")" && pwd)"
job="$(mktemp -d)"
# Rootful Docker (CI) leaves root-owned files in the job dir: empty it from inside the container.
cleanup() {
  docker run --rm -v "$job:/work" --entrypoint sh "$image" -c 'rm -rf /work/* /work/.[!.]* 2>/dev/null; true' >/dev/null 2>&1 || true
  rm -rf "$job" 2>/dev/null || true
}
trap cleanup EXIT
chmod 0777 "$job"
fail() { echo "FAIL: $*" >&2; exit 1; }
run() {
  docker run --rm --cap-drop ALL --security-opt no-new-privileges --memory 4g --pids-limit 512 \
    -v "$job:/work" "$image" "$@"
}

# The sandbox flags took effect, and the image is root without capabilities.
[ "$(run id -u)" = "0" ] || fail "image should run as root"
run grep -q '^CapEff:[[:space:]]*0*$' /proc/self/status || fail "capabilities were not dropped"
run grep -q '^NoNewPrivs:[[:space:]]*1' /proc/self/status || fail "no-new-privileges was not set"
[ "$(run pwd)" = "/work" ] || fail "working directory should be /work"

# Every tool the worker promises is present and runs.
for t in sh bash tar make cmake pkg-config git curl python3 pip3 jq unzip xz shellcheck bats rsync gcc g++ uv uvx pdftotext pdftoppm; do
  run sh -c "command -v $t >/dev/null" || fail "missing tool: $t"
done
run sh -c 'test -s /etc/ssl/certs/ca-certificates.crt' || fail "no CA certificates"
if run sh -c 'command -v ssh || command -v docker' >/dev/null 2>&1; then
  fail "ssh and docker clients must not be in the image"
fi

# Build and run a C program with make and with cmake, writing to the job dir.
cp "$here/tests/hello.c" "$here/tests/Makefile" "$here/tests/CMakeLists.txt" "$job/"
run sh -c 'make -s && ./hello' | grep -qx "hello from make" || fail "make build failed"
[ -x "$job/hello" ] || fail "build output not written to the job dir"
run sh -c 'rm -f hello && cmake -S . -B build >/dev/null && cmake --build build >/dev/null && build/hello-cmake' \
  | grep -qx "hello from make" || fail "cmake build failed"

# Python: venv plus pip, offline (--no-index with no packages is a no-op that must succeed).
run sh -c 'python3 -m venv /tmp/v && /tmp/v/bin/pip --version >/dev/null && /tmp/v/bin/python -c "import sys; print(sys.prefix)"' \
  | grep -qx /tmp/v || fail "venv failed"

# PyYAML is importable, and uv runs a PEP 723 script (no dependencies, so no network).
run python3 -c 'import yaml; print(yaml.safe_load("a: 1")["a"])' | grep -qx 1 || fail "PyYAML missing"
cat >"$job/pep723.py" <<'PY'
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
print("hello from uv")
PY
run uv run --offline --script pep723.py | grep -qx "hello from uv" || fail "uv run --script failed"
run pdftotext -v >/dev/null 2>&1 || fail "pdftotext does not run"

# jq, tar, unzip, xz round trip.
run sh -c 'echo "{\"a\":1}" | jq -r .a && echo data >f && tar -cJf f.tar.xz f && xz -dc f.tar.xz | tar -tf -' \
  | tr '\n' ' ' | grep -q '^1 f $' || fail "jq/tar/xz round trip failed"

# shellcheck and bats: clean input passes, bad input fails.
cp "$here/tests/good.sh" "$here/tests/bad.sh" "$here/tests/pass.bats" "$here/tests/fail.bats" "$job/"
run shellcheck good.sh || fail "shellcheck rejected a clean script"
if run shellcheck bad.sh >/dev/null 2>&1; then fail "shellcheck accepted a bad script"; fi
run bats pass.bats >/dev/null || fail "bats failed a passing test"
if run bats fail.bats >/dev/null 2>&1; then fail "bats passed a failing test"; fi

# Recon tools, offline so that nothing can reach a real target.
cp "$here/tests/recon.sh" "$job/"
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges --memory 4g --pids-limit 512 \
  -v "$job:/work" "$image" bash recon.sh || fail "recon tool checks failed"

echo "smoke test passed"
