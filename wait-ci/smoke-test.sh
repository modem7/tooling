#!/usr/bin/env bash
# Build checks for the image: usage wait-ci/smoke-test.sh [image]
# No network and no real token: a stub `gh` (tests/gh) plays GitHub.
set -euo pipefail

image="${1:-tooling-wait-ci:dev}"
here="$(cd "$(dirname "$0")" && pwd)"
tmp="$(mktemp -d)"
chmod 0755 "$tmp"
trap 'rm -rf "$tmp"' EXIT

token="ghp_FAKE0000000000000000000000000000TOKEN"
sha="0123456789abcdef0123456789abcdef01234567"
fail() { echo "FAIL: $*" >&2; exit 1; }

# A check-runs document: runs "name:status:conclusion ..."
runs() {
  local out="" id=1 spec n s c
  for spec in "$@"; do
    IFS=: read -r n s c <<<"$spec"
    out+="${out:+,}{\"id\":$id,\"name\":\"$n\",\"status\":\"$s\",\"conclusion\":$([ -n "$c" ] && echo "\"$c\"" || echo null),\"html_url\":\"https://example.invalid/run/$id\"}"
    id=$((id + 1))
  done
  printf '{"check_runs":[%s]}\n' "$out"
}

# scenario NAME: fresh state dir; later calls to `seq` add runs.N.json.
scenario() { rm -rf "$tmp/s"; mkdir "$tmp/s"; echo "$sha" >"$tmp/s/head"; chmod 0777 "$tmp/s"; }
seq() { local n="$1"; shift; runs "$@" >"$tmp/s/runs.$n.json"; chmod 0644 "$tmp/s/runs.$n.json"; }

# wait_ci ARGS...: runs the image with the stub gh first on PATH. Sets rc and $out.
wait_ci() {
  rc=0
  out=$(docker run --rm -e GH_TOKEN="$token" -e STUB_DIR=/stub ${STUB_ENV:+$STUB_ENV} \
    -e PATH=/opt/stub:/usr/local/bin:/usr/bin:/bin \
    -v "$here/tests:/opt/stub:ro" -v "$tmp/s:/stub" "$image" "$@" 2>&1) || rc=$?
}
expect() { # exit-code text
  [ "$rc" -eq "$1" ] || { echo "$out" >&2; fail "expected exit $1, got $rc"; }
  [ -z "${2:-}" ] || grep -qF -- "$2" <<<"$out" || { echo "$out" >&2; fail "expected '$2' in output"; }
  grep -qF "$token" <<<"$out" && fail "the token was printed"
  return 0
}
calls() { cat "$tmp/s/calls" 2>/dev/null || true; }

# Usage errors exit 2, and the token never appears in the stub's argv.
scenario; wait_ci;                         expect 2 "give the repository"
wait_ci o/r;                               expect 2 "give --pr or --sha"
wait_ci o/r --pr 1 --sha "$sha";           expect 2 "only one of"
wait_ci o/r --pr x;                        expect 2 "whole number"
wait_ci o/r --sha zzz;                     expect 2 "hex"
STUB_ENV="-e STUB_NOAUTH=1"; rc=0
out=$(docker run --rm -e STUB_DIR=/stub -e STUB_NOAUTH=1 -e PATH=/opt/stub:/usr/local/bin:/usr/bin:/bin \
  -v "$here/tests:/opt/stub:ro" -v "$tmp/s:/stub" "$image" o/r --pr 1 2>&1) || rc=$?
STUB_ENV=""; expect 2 "no GitHub token"

# Commit mode: pending then success -> 0 (poll, since a sha has no events).
scenario; seq 1 "build:in_progress:" "lint:completed:success"; seq 2 "build:completed:success" "lint:completed:success"
wait_ci o/r --sha "$sha" --settle 0 --interval 5 --timeout 60
expect 0 "PASS: 2 check(s) passed on 0123456789ab"
grep -q "event listen" "$tmp/s/calls" && fail "a commit wait must not use events"
grep -qF "$token" "$tmp/s/calls" && fail "token leaked into gh arguments"

# Failure: compact summary names the failing check; neutral and skipped are fine.
scenario; seq 1 "build:completed:failure" "lint:in_progress:" "docs:completed:skipped"
wait_ci o/r --sha "$sha" --timeout 60
expect 1 "FAIL: 1 of 3 check(s) failed"
grep -qF "  build: failure  https://example.invalid/run/1" <<<"$out" || fail "failing check not listed"
grep -qF "lint: in_progress" <<<"$out" || fail "fail-fast should list what was still pending"
# --no-fail-fast waits for the rest first.
seq 2 "build:completed:failure" "lint:completed:success" "docs:completed:skipped"
rm -f "$tmp/s/n"
wait_ci o/r --sha "$sha" --no-fail-fast --interval 5 --timeout 60
expect 1 "FAIL: 1 of 3"
[ "$(cat "$tmp/s/n")" -ge 2 ] || fail "--no-fail-fast returned before the rest finished"
for c in cancelled timed_out action_required; do
  scenario; seq 1 "x:completed:$c"; wait_ci o/r --sha "$sha"; expect 1 "x: $c"
done

# A re-run supersedes: only the newest run of a name counts.
scenario; printf '{"check_runs":[{"id":1,"name":"build","status":"completed","conclusion":"failure"},{"id":2,"name":"build","status":"completed","conclusion":"success"}]}\n' >"$tmp/s/runs.1.json"
wait_ci o/r --sha "$sha" --settle 0; expect 0 "PASS: 1 check(s)"

# Legacy commit statuses count too.
scenario; seq 1 "build:completed:success"; echo '{"statuses":[{"context":"ci/other","state":"failure","target_url":"https://example.invalid/s"}]}' >"$tmp/s/status.json"
wait_ci o/r --sha "$sha"; expect 1 "ci/other: failure"

# Never finishes -> timeout, exit 3. No checks at all -> appear timeout, exit 3.
scenario; seq 1 "build:in_progress:"
wait_ci o/r --sha "$sha" --timeout 3 --interval 5; expect 3 "TIMEOUT: still not finished"
grep -qF "build: in_progress" <<<"$out" || fail "pending check not listed on timeout"
scenario; seq 1
wait_ci o/r --sha "$sha" --appear-timeout 3 --timeout 60 --interval 5; expect 3 "no checks appeared"

# PR mode uses events, then success. The head is read from the PR.
scenario; seq 1 "build:in_progress:"; seq 2 "build:completed:success"
wait_ci o/r --pr 7 --settle 0 --timeout 60; expect 0 "PASS"
grep -q "event listen --resource https://github.com/o/r/pull/7 --count 1" "$tmp/s/calls" || fail "PR wait did not use gh event listen"
grep -q "pr view 7 --repo o/r" "$tmp/s/calls" || fail "PR head was not read"
# Events unavailable (old gh): falls back to reading on an interval.
scenario; seq 1 "build:in_progress:"; seq 2 "build:completed:success"
STUB_ENV="-e STUB_EVENTS=0"; wait_ci o/r --pr 7 --settle 0 --interval 5 --timeout 60; STUB_ENV=""
expect 0 "PASS"; grep -q "event listen --resource" "$tmp/s/calls" && fail "used events although gh has none"
# Events break at run time (exit 1): fall back, do not spin.
scenario; seq 1 "build:in_progress:"; seq 2 "build:completed:success"
STUB_ENV="-e STUB_EVENT_RC=1"; wait_ci o/r --pr 7 --settle 0 --interval 5 --timeout 60; STUB_ENV=""
expect 0 "PASS"; [ "$(grep -c 'event listen --resource' "$tmp/s/calls")" -le 1 ] || fail "kept retrying a broken event listen"

# Settle: a workflow that starts late is not missed.
scenario; seq 1 "quick:completed:success"; seq 2 "quick:completed:success" "slow:in_progress:"; seq 3 "quick:completed:success" "slow:completed:success"
wait_ci o/r --sha "$sha" --settle 3 --interval 5 --timeout 60; expect 0 "PASS: 2 check(s)"

# A failing API gives up after five tries instead of waiting out the timeout.
scenario; seq 1 "build:completed:success"
STUB_ENV="-e STUB_API_FAIL=1"; wait_ci o/r --sha "$sha" --interval 5 --timeout 600; STUB_ENV=""
expect 1 "GitHub API failed 5 times"

# The image bakes in no token.
docker run --rm --entrypoint sh "$image" -c 'env | grep -Ei "token|ghp_" && exit 1; ! test -e /tmp/.config/gh' \
  || fail "token or gh config baked into the image"

echo "smoke test passed"
