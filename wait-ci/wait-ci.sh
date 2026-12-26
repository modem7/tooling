#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)

# Wait for the checks of a GitHub PR or commit to finish.
#
#   wait-ci [options] OWNER/REPO (--pr NUMBER | --sha SHA)
#
# Exit: 0 every check passed, 1 a check failed (or the API kept failing),
#       2 usage error, 3 timed out (or no checks ever appeared).
#
#   wait-ci release-check <tool>-v<version> [options]   (see --help)
#
# For a human terminal and for CI or automation. NOT for agent sessions: agents
# must not poll CI; Auto-fix and the desktop app deliver CI events instead.
set -euo pipefail

timeout=2700 appear_timeout=600 interval=30 slice=300 settle=20 fail_fast=1
repo="" pr="" sha=""
max_errors=5

usage() {
  cat <<'USAGE'
usage: wait-ci [options] OWNER/REPO (--pr NUMBER | --sha SHA)

  --pr N               wait for the checks on the head of pull request N
  --sha SHA            wait for the checks on a commit
  --timeout SECS       give up (exit 3) after this long (default 2700)
  --appear-timeout S   give up (exit 3) if no check exists after this long (default 600)
  --interval SECS      seconds between reads when not using events (default 30, minimum 5)
  --settle SECS        once all checks pass, wait this long and read again, so a
                       workflow that starts late is not missed (default 20)
  --no-fail-fast       when a check fails, still wait for the rest before exiting 1
  -h, --help           this text

       wait-ci release-check TAG [--repo OWNER/REPO] [--workflow FILE]
                             [--timeout SECS] [--appear-timeout SECS] [--interval SECS]
  after a <tool>-v<version> tag is pushed: wait for the release workflow run
  for that tag to succeed, then check ghcr.io/OWNER/REPO-<tool>:<version> and
  :latest pull anonymously (no token sent). Defaults: modem7/tooling, release.yml,
  --timeout 1800, --appear-timeout 300, --interval 30. Exit 0 ok, 1 run failed or
  image missing or private, 2 usage error, 3 timed out.

Needs gh and jq, and a token: GH_TOKEN in the environment (never a flag).
Exit: 0 all passed, 1 something failed, 2 usage error, 3 timed out.
For a pull request it waits on `gh event listen` where available, re-reading
the checks after each event; otherwise it reads every --interval seconds.
USAGE
}
die() { echo "error: $*" >&2; exit 2; }
num() { case "$2" in ''|*[!0-9]*) die "$1 needs a whole number, got '$2'";; esac; }

# ---- release-check ---------------------------------------------------------
release_check() {
  local rrepo=modem7/tooling workflow=release.yml rtimeout=1800 rappear=300 rinterval=30 tag="" ref
  while [ $# -gt 0 ]; do
    case "$1" in
      --repo) [ $# -ge 2 ] || die "--repo needs a value"; rrepo=$2; shift 2 ;;
      --workflow) [ $# -ge 2 ] || die "--workflow needs a value"; workflow=$2; shift 2 ;;
      --timeout) [ $# -ge 2 ] || die "--timeout needs a value"; num --timeout "$2"; rtimeout=$2; shift 2 ;;
      --appear-timeout) [ $# -ge 2 ] || die "--appear-timeout needs a value"; num --appear-timeout "$2"; rappear=$2; shift 2 ;;
      --interval) [ $# -ge 2 ] || die "--interval needs a value"; num --interval "$2"; rinterval=$2; shift 2 ;;
      -h|--help) usage; exit 0 ;;
      -*) usage >&2; die "unknown option $1" ;;
      *) [ -z "$tag" ] || die "unexpected argument $1"; tag=$1; shift ;;
    esac
  done
  [ -n "$tag" ] || die "give the release tag, for example wait-ci-v0.2.0"
  printf '%s' "$tag" | grep -Eq '^[a-z0-9-]+-v[0-9]+\.[0-9]+\.[0-9]+$' || die "tag must look like <tool>-v<major>.<minor>.<patch>"
  printf '%s' "$rrepo" | grep -Eq '^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$' || die "give --repo as OWNER/REPO"
  printf '%s' "$workflow" | grep -Eq '^[A-Za-z0-9_.-]+\.ya?ml$' || die "--workflow must be a workflow file name"
  [ "$rinterval" -ge 5 ] || rinterval=5
  command -v gh >/dev/null || die "gh is not installed"
  command -v jq >/dev/null || die "jq is not installed"
  command -v curl >/dev/null || die "curl is not installed"
  if [ -z "${GH_TOKEN:-}" ] && ! gh auth token >/dev/null 2>&1; then
    die "no GitHub token: set GH_TOKEN in the environment"
  fi
  local tool=${tag%-v*} version=${tag##*-v}
  local owner=${rrepo%%/*} rname=${rrepo##*/}
  local path; path=$(printf '%s/%s-%s' "$owner" "$rname" "$tool" | tr 'A-Z' 'a-z')
  local t0 errs=0 runs run st concl url msg last=""
  t0=$(now)

  # 1. the release run for this tag
  while :; do
    local el=$(( $(now) - t0 ))
    if runs=$(gh run list --repo "$rrepo" --workflow "$workflow" --branch "$tag" --limit 5 \
        --json databaseId,status,conclusion,url 2>/dev/null); then errs=0; else
      errs=$((errs + 1))
      if [ "$errs" -ge "$max_errors" ]; then
        echo "ERROR: GitHub API failed $errs times in a row (bad repo, workflow or token, rate limit or outage)" >&2
        exit 1
      fi
      echo "GitHub API request failed ($errs/$max_errors), retrying" >&2
      sleep "$rinterval"; continue
    fi
    run=$(jq -c '.[0] // empty' <<<"$runs")
    if [ -z "$run" ]; then
      if [ "$el" -ge "$rappear" ]; then
        echo "TIMEOUT: no $workflow run for $tag appeared after ${rappear}s"; exit 3
      fi
      msg="no run yet"
    else
      st=$(jq -r .status <<<"$run"); concl=$(jq -r '.conclusion // ""' <<<"$run"); url=$(jq -r '.url // ""' <<<"$run")
      if [ "$st" = completed ]; then
        if [ "$concl" = success ]; then echo "run:   success  $url"; break; fi
        echo "FAIL: $workflow for $tag finished with '$concl'"; echo "  $url"; exit 1
      fi
      msg="run $st"
    fi
    [ "$msg" = "$last" ] || { echo "waiting: $msg (${el}s)" >&2; last=$msg; }
    if [ "$el" -ge "$rtimeout" ]; then
      echo "TIMEOUT: $workflow for $tag still not finished after ${rtimeout}s"; [ -z "${url:-}" ] || echo "  $url"; exit 3
    fi
    local rem=$(( rtimeout - el ))
    sleep "$(( rinterval < rem ? rinterval : rem ))"
  done

  # 2. anonymous pull check. No GitHub token is used or sent here: a private
  # package must fail. The bearer token from the registry goes to curl on stdin
  # (never in argv) and is never printed.
  local reg=${WAIT_CI_REGISTRY:-https://ghcr.io} bad=0 r code tok tb
  for r in "$version" latest; do
    code=000; tok=""
    for _ in 1 2 3; do
      tb=$(curl -sS --max-time 20 "$reg/token?scope=repository:$path:pull" 2>/dev/null) || tb=""
      tok=$(jq -r '.token // empty' <<<"$tb" 2>/dev/null) || tok=""
      if printf '%s' "$tok" | grep -Eq '^[A-Za-z0-9._~+/=-]+$'; then
        code=$(printf 'header = "Authorization: Bearer %s"\n' "$tok" | curl -sS -K - --max-time 20 -o /dev/null -w '%{http_code}' \
          -H 'Accept: application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json' \
          "$reg/v2/$path/manifests/$r" 2>/dev/null) || code=000
      else code=000; fi
      case "$code" in 000|5??) sleep 2 ;; *) break ;; esac
    done
    case "$code" in
      200) echo "image: ghcr.io/$path:$r  anonymous pull ok" ;;
      401|403) echo "FAIL: ghcr.io/$path:$r not pullable anonymously (HTTP $code): package is private, or does not exist"; bad=1 ;;
      404) echo "FAIL: ghcr.io/$path:$r does not exist (HTTP 404)"; bad=1 ;;
      *) echo "FAIL: ghcr.io/$path:$r registry check failed (HTTP $code)"; bad=1 ;;
    esac
  done
  [ "$bad" -eq 0 ] || exit 1
  echo "PASS: $tag released: run succeeded, :$version and :latest pull anonymously"
  exit 0
}

if [ "${1:-}" = release-check ]; then shift; start=0; now() { date +%s; }; release_check "$@"; fi

while [ $# -gt 0 ]; do
  case "$1" in
    --pr) [ $# -ge 2 ] || die "--pr needs a value"; pr=$2; shift 2 ;;
    --sha) [ $# -ge 2 ] || die "--sha needs a value"; sha=$2; shift 2 ;;
    --timeout) [ $# -ge 2 ] || die "--timeout needs a value"; num --timeout "$2"; timeout=$2; shift 2 ;;
    --appear-timeout) [ $# -ge 2 ] || die "--appear-timeout needs a value"; num --appear-timeout "$2"; appear_timeout=$2; shift 2 ;;
    --interval) [ $# -ge 2 ] || die "--interval needs a value"; num --interval "$2"; interval=$2; shift 2 ;;
    --settle) [ $# -ge 2 ] || die "--settle needs a value"; num --settle "$2"; settle=$2; shift 2 ;;
    --no-fail-fast) fail_fast=0; shift ;;
    -h|--help) usage; exit 0 ;;
    -*) usage >&2; die "unknown option $1" ;;
    *) [ -z "$repo" ] || die "unexpected argument $1"; repo=$1; shift ;;
  esac
done
case "$repo" in */*) ;; *) usage >&2; die "give the repository as OWNER/REPO" ;; esac
[ -n "$pr$sha" ] || die "give --pr or --sha"
[ -z "$pr" ] || [ -z "$sha" ] || die "give only one of --pr and --sha"
[ -z "$pr" ] || num --pr "$pr"
[ -z "$sha" ] || case "$sha" in *[!0-9a-fA-F]*) die "--sha must be a hex commit id" ;; esac
[ "$interval" -ge 5 ] || interval=5
command -v gh >/dev/null || die "gh is not installed"
command -v jq >/dev/null || die "jq is not installed"
if [ -z "${GH_TOKEN:-}" ] && ! gh auth token >/dev/null 2>&1; then
  die "no GitHub token: set GH_TOKEN in the environment"
fi

# Prefer events for a PR when this gh has them.
use_events=0
if [ -n "$pr" ] && gh event listen --help >/dev/null 2>&1; then use_events=1; fi

prurl="https://github.com/$repo/pull/$pr"
now() { date +%s; }
start=$(now)
errors=0

# Sets $sha (re-read from the PR each time, so a push is followed) and $items.
read_state() {
  local runs statuses
  if [ -n "$pr" ]; then
    sha=$(gh pr view "$pr" --repo "$repo" --json headRefOid --jq .headRefOid) || return 1
  fi
  runs=$(gh api "repos/$repo/commits/$sha/check-runs?per_page=100" --paginate | jq -s '[.[].check_runs[]?]') || return 1
  statuses=$(gh api "repos/$repo/commits/$sha/status" | jq '.statuses // []') || return 1
  items=$(jq -n --argjson r "$runs" --argjson s "$statuses" '
    ($r | group_by(.name) | map(max_by(.id)) | map({
        name, detail: (.conclusion // .status), url: (.html_url // ""),
        state: (if .status != "completed" then "pending"
                elif (.conclusion | IN("success", "neutral", "skipped")) then "pass"
                else "fail" end)}))
    + ($s | map({name: .context, detail: .state, url: (.target_url // ""),
        state: (if .state == "success" then "pass" elif .state == "pending" then "pending" else "fail" end)}))')
}

count() { jq --arg s "$1" '[.[] | select(.state == $s)] | length' <<<"$items"; }
list() { jq -r --arg s "$1" '.[] | select(.state == $s) | "  \(.name): \(.detail)" + (if .url != "" then "  \(.url)" else "" end)' <<<"$items"; }
short() { printf '%.12s' "$sha"; }

last="" green_since=0 green_total=-1
while :; do
  elapsed=$(( $(now) - start ))
  if read_state 2>/dev/null; then errors=0; else
    errors=$((errors + 1))
    if [ "$errors" -ge "$max_errors" ]; then
      echo "ERROR: GitHub API failed $errors times in a row (bad repo, PR or sha, token, rate limit or outage)" >&2
      exit 1
    fi
    echo "GitHub API request failed ($errors/$max_errors), retrying" >&2
    sleep "$interval"; continue
  fi
  total=$(jq length <<<"$items"); pass=$(count pass); fail=$(count fail); pending=$(count pending)

  if [ "$fail" -gt 0 ] && { [ "$fail_fast" -eq 1 ] || [ "$pending" -eq 0 ]; }; then
    echo "FAIL: $fail of $total check(s) failed on $(short)"
    list fail
    [ "$pending" -eq 0 ] || { echo "still pending:"; list pending; }
    exit 1
  fi
  if [ "$total" -eq 0 ]; then
    if [ "$elapsed" -ge "$appear_timeout" ]; then
      echo "TIMEOUT: no checks appeared on $(short) after ${appear_timeout}s"
      exit 3
    fi
    msg="no checks yet"
  elif [ "$pending" -eq 0 ] && [ "$fail" -eq 0 ]; then
    if [ "$green_total" -ne "$total" ]; then green_total=$total; green_since=$(now); fi
    held=$(( $(now) - green_since ))
    if [ "$held" -ge "$settle" ]; then
      echo "PASS: $pass check(s) passed on $(short)"
      exit 0
    fi
    msg="all $total passed, confirming"
  else
    green_total=-1
    msg="$pending pending, $pass passed"
  fi
  [ "$msg" = "$last" ] || { echo "waiting: $msg (${elapsed}s)" >&2; last=$msg; }

  if [ "$elapsed" -ge "$timeout" ]; then
    echo "TIMEOUT: still not finished on $(short) after ${timeout}s ($pending pending, $pass passed, $fail failed)"
    [ "$pending" -eq 0 ] || list pending
    exit 3
  fi

  remaining=$(( timeout - elapsed ))
  if [ "$green_total" -ge 0 ]; then
    # Confirming: one read after the settle time, not a tight loop.
    wait_for=$(( settle - ($(now) - green_since) )); [ "$wait_for" -ge 1 ] || wait_for=1
    sleep "$(( wait_for < remaining ? wait_for : remaining ))"
  elif [ "$use_events" -eq 1 ]; then
    # Wait for a check-suite or head change, but never longer than $slice, so a
    # missed event costs at most that. Any exit other than event (0) or timeout (8)
    # means events are unusable here: fall back to reading every $interval.
    w=$(( slice < remaining ? slice : remaining )); [ "$w" -ge 1 ] || w=1
    rc=0
    gh event listen --resource "$prurl" --count 1 --timeout "${w}s" \
      --event com.github.pull_request.check_suite.status.changed.v1,com.github.pull_request.head.changed.v1 \
      >/dev/null 2>&1 || rc=$?
    case "$rc" in
      0) sleep 2 ;;
      8) ;;
      *) use_events=0; echo "gh event listen unavailable (exit $rc); reading every ${interval}s" >&2; sleep "$interval" ;;
    esac
  else
    sleep "$(( interval < remaining ? interval : remaining ))"
  fi
done
