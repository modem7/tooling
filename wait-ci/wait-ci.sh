#!/usr/bin/env bash
# Wait for the checks of a GitHub PR or commit to finish.
#
#   wait-ci [options] OWNER/REPO (--pr NUMBER | --sha SHA)
#
# Exit: 0 every check passed, 1 a check failed (or the API kept failing),
#       2 usage error, 3 timed out (or no checks ever appeared).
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

Needs gh and jq, and a token: GH_TOKEN in the environment (never a flag).
Exit: 0 all passed, 1 something failed, 2 usage error, 3 timed out.
For a pull request it waits on `gh event listen` where available, re-reading
the checks after each event; otherwise it reads every --interval seconds.
USAGE
}
die() { echo "error: $*" >&2; exit 2; }
num() { case "$2" in ''|*[!0-9]*) die "$1 needs a whole number, got '$2'";; esac; }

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
