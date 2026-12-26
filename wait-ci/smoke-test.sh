#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)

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

# ---- release-check ----
# rl N STATUS CONCLUSION: the Nth `gh run list` answer ("none" = no run yet).
rl() { local n=$1 st=$2 c=${3:-}
  if [ "$st" = none ]; then echo '[]' >"$tmp/s/rl.$n.json"; else
    printf '[{"databaseId":9,"status":"%s","conclusion":"%s","url":"https://example.invalid/runs/9"}]\n' "$st" "$c" >"$tmp/s/rl.$n.json"; fi
  chmod 0644 "$tmp/s/rl.$n.json"; }
reg() { mkdir -p "$tmp/s/reg"; chmod 0777 "$tmp/s/reg"; printf '%s' "$2" >"$tmp/s/reg/$1"; chmod 0644 "$tmp/s/reg/$1"; }
rc_calls() { cat "$tmp/s/curl_calls" 2>/dev/null || true; }
tag=wait-ci-v0.2.0

# Usage errors: bad tags are refused before anything runs.
scenario
wait_ci release-check;                              expect 2 "give the release tag"
for bad in 'wait-ci-0.2.0' 'Wait-ci-v0.2.0' 'wait-ci-v0.2' 'wait-ci-v0.2.0-rc1' 'v1.0.0' 'a/b-v1.0.0' 'x-v1.0.0;id' 'x y-v1.0.0'; do
  wait_ci release-check "$bad";                     expect 2 "tag must look like"
done
wait_ci release-check "$tag" extra;                 expect 2 "unexpected argument"
wait_ci release-check "$tag" --repo nope;           expect 2 "OWNER/REPO"
wait_ci release-check "$tag" --workflow '../x';     expect 2 "workflow file name"
wait_ci release-check "$tag" --timeout x;           expect 2 "whole number"
wait_ci release-check --help;                       expect 0 "release-check TAG"
[ ! -e "$tmp/s/calls" ] || fail "a bad tag reached gh"

# Success: run in progress, then success; both tags pull anonymously.
scenario; rl 1 none; rl 2 in_progress; rl 3 completed success
wait_ci release-check "$tag" --interval 5 --timeout 60
expect 0 "PASS: wait-ci-v0.2.0 released"
grep -qF "ghcr.io/modem7/tooling-wait-ci:0.2.0  anonymous pull ok" <<<"$out" || fail "version image not reported"
grep -qF "ghcr.io/modem7/tooling-wait-ci:latest  anonymous pull ok" <<<"$out" || fail "latest image not reported"
grep -q "run list --repo modem7/tooling --workflow release.yml --branch wait-ci-v0.2.0" "$tmp/s/calls" || fail "run was not looked up by tag"
grep -qF "token?scope=repository:modem7/tooling-wait-ci:pull" "$tmp/s/curl_calls" || fail "anonymous token not requested for the right package"
grep -qF "manifests/0.2.0" "$tmp/s/curl_calls" && grep -qF "manifests/latest" "$tmp/s/curl_calls" || fail "manifests not both checked"
grep -qF "$token" "$tmp/s/curl_calls" && fail "GitHub token reached curl"
grep -qF "anon-secret-token" "$tmp/s/curl_calls" && fail "registry token in curl arguments"
grep -qF "anon-secret-token" <<<"$out" && fail "registry token printed"

# Failed run: exit 1, image not checked.
scenario; rl 1 completed failure
wait_ci release-check "$tag"
expect 1 "finished with 'failure'"; [ ! -e "$tmp/s/curl_calls" ] || fail "images checked after a failed run"
scenario; rl 1 completed cancelled
wait_ci release-check "$tag"; expect 1 "finished with 'cancelled'"

# Run succeeded but the image is missing (404), for the version and for latest.
scenario; rl 1 completed success; reg 0.2.0 404
wait_ci release-check "$tag"; expect 1 "tooling-wait-ci:0.2.0 does not exist"
scenario; rl 1 completed success; reg latest 404
wait_ci release-check "$tag"; expect 1 "tooling-wait-ci:latest does not exist"
grep -qF "anonymous pull ok" <<<"$out" || fail "the good tag should still be reported"

# Private package: anonymous manifest gives 401 (or 403).
scenario; rl 1 completed success; reg 0.2.0 401; reg latest 401
wait_ci release-check "$tag"; expect 1 "not pullable anonymously (HTTP 401)"
scenario; rl 1 completed success; reg 0.2.0 403
wait_ci release-check "$tag"; expect 1 "(HTTP 403)"
# Registry token refused.
scenario; rl 1 completed success
STUB_ENV="-e STUB_TOKEN_FAIL=1"; wait_ci release-check "$tag"; STUB_ENV=""
expect 1 "registry check failed"

# Timeouts: run never finishes, run never appears.
scenario; rl 1 in_progress
wait_ci release-check "$tag" --interval 5 --timeout 3; expect 3 "still not finished after 3s"
scenario; rl 1 none
wait_ci release-check "$tag" --interval 5 --appear-timeout 3 --timeout 60; expect 3 "appeared after 3s"

# Another repo and tool name are mapped into the image path.
scenario; rl 1 completed success
wait_ci release-check my-tool-v1.2.3 --repo Acme/stuff; expect 0 "ghcr.io/acme/stuff-my-tool:1.2.3"

# Existing behaviour is untouched: a repo called release-check is not special once it has a slash.
scenario; wait_ci release-check/x --pr 1 --sha "$sha"; expect 2 "only one of"

# The image bakes in no token.
docker run --rm --entrypoint sh "$image" -c 'env | grep -Ei "token|ghp_" && exit 1; ! test -e /tmp/.config/gh' \
  || fail "token or gh config baked into the image"

echo "smoke test passed"
