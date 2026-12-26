#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)

# Build checks for the image: usage repo-check/smoke-test.sh [image]
set -euo pipefail

image="${1:-tooling-repo-check:dev}"
here="$(cd "$(dirname "$0")" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

today=2026-12-15
run() { # dir args...
  local dir="$1"; shift
  docker run --rm -v "$dir:/work:ro" "$image" --name sample-repo --today "$today" "$@"
}
fail() { echo "FAIL: $*" >&2; exit 1; }

expect_pass() { # dir args...
  local dir="$1"; shift
  run "$dir" "$@" >"$tmp/out" 2>&1 || { cat "$tmp/out" >&2; fail "expected a pass: $dir $*"; }
}
expect_fail() { # dir expected-text args...
  local dir="$1" want="$2"; shift 2
  local rc=0
  run "$dir" "$@" >"$tmp/out" 2>&1 || rc=$?
  [ "$rc" -eq 1 ] || { cat "$tmp/out" >&2; fail "expected exit 1, got $rc: $dir $*"; }
  grep -qF -- "$want" "$tmp/out" || { cat "$tmp/out" >&2; fail "expected '$want' in output: $dir $*"; }
}

good="$here/examples/good"
bad="$here/examples/bad"

# The compliant tree passes, with and without JSON.
expect_pass "$good"
run "$good" --json >"$tmp/out"; grep -q '"ok": true' "$tmp/out" || fail "--json did not report ok"

# Each bad variant fails with a readable file: message.
expect_fail "$bad/missing-file"        "CONTRIBUTING.md: [files] missing"
expect_fail "$bad/license-name"        "LICENSE: [files] missing (found LICENCE.txt"
expect_fail "$bad/settings-no-extends" "first line must be '_extends: .github'"
expect_fail "$bad/settings-partial"    "repository block is missing: has_wiki"
expect_fail "$bad/settings-branch"     'repository.default_branch must be "master", found "main"'
expect_fail "$bad/settings-delete"     "repository.delete_branch_on_merge must be true"
expect_fail "$bad/settings-labels"     "has a 'labels:' block"
expect_fail "$bad/settings-protection" "has a 'branches:' block"
expect_fail "$bad/gitignore"           ".gitignore: [gitignore] missing line: .desloppify/"
expect_fail "$bad/license-year"        "copyright year must be 2026"
expect_fail "$bad/license-holder"      "expected 'Copyright (c) <year> Alex Lane (modem7)'"
expect_fail "$bad/renovate"            "extends must include github>modem7/renovate-config"
expect_fail "$bad/funding"             ".github/FUNDING.yml: [extras]"
expect_fail "$bad/gitattributes"       "missing default rule"
expect_fail "$bad/license-year"        '"check": "license"' --json

# The licence year follows "today": a range ending in the current year and last year's date both behave.
mkdir "$tmp/range"; cp -r "$good/." "$tmp/range/"; sed -i 's/2026 Alex/2020-2026 Alex/' "$tmp/range/LICENSE"
expect_pass "$tmp/range"
expect_pass "$bad/license-year" --today 2022-03-01 --skip files   # 2022 is "current" on that date
expect_fail "$tmp/range" "must be 2027" --today 2027-01-01

# The older short holder name is still accepted.
mkdir "$tmp/short"; cp -r "$good/." "$tmp/short/"; sed -i 's/Alex Lane (modem7)/modem7/' "$tmp/short/LICENSE"
expect_pass "$tmp/short"

# The wakatime mismatch is only a warning.
expect_pass "$bad/wakatime"
run "$bad/wakatime" >"$tmp/out" 2>&1; grep -qF "warning: is 'ChangeMe'" "$tmp/out" || fail "wakatime warning missing"

# --check / --skip select checks; unknown names and nothing-to-run are usage errors (exit 2).
expect_pass "$bad/gitignore" --skip gitignore
expect_pass "$bad/gitignore" --check files,license
expect_fail "$bad/gitignore" "[gitignore]" --check gitignore
for args in "--check nope" "--skip files,settings,gitignore,license,renovate,wakatime,extras,gitattributes" "--today yesterday"; do
  rc=0; run "$good" $args >/dev/null 2>&1 || rc=$?
  [ "$rc" -eq 2 ] || fail "'$args' should exit 2, got $rc"
done
rc=0; docker run --rm -v "$tmp:/work:ro" "$image" nonexistent >/dev/null 2>&1 || rc=$?
[ "$rc" -eq 2 ] || fail "missing path should exit 2, got $rc"
# A mount this user cannot read is a usage/setup error, not a crash.
mkdir -m 0700 "$tmp/private"; touch "$tmp/private/x"
rc=0; docker run --rm --user 4242:4242 -v "$tmp/private:/work:ro" "$image" >"$tmp/out" 2>&1 || rc=$?
[ "$rc" -eq 2 ] && ! grep -q Traceback "$tmp/out" || { cat "$tmp/out" >&2; fail "unreadable mount should exit 2 without a traceback (rc=$rc)"; }

# CRLF committed without an eol=crlf rule is flagged; a .bat file with a rule is not.
repo="$tmp/repo"
cp -r "$good" "$repo"
printf 'echo one\r\n' >"$repo/run.bat"
printf 'a\r\nb\r\n' >"$repo/notes.txt"
git -C "$repo" init -q -b master
git -C "$repo" -c core.autocrlf=false add -A --renormalize 2>/dev/null || git -C "$repo" add -A
# Force CRLF into the index for notes.txt regardless of the text=auto rule.
blob=$(git -C "$repo" hash-object -w --no-filters "$repo/notes.txt")
git -C "$repo" update-index --add --cacheinfo 100644,"$blob",notes.txt
chmod -R a+rX "$repo"
expect_fail "$repo" "notes.txt: [gitattributes] CRLF in the index" --check gitattributes
run "$repo" --check gitattributes >"$tmp/out" 2>&1 || true
grep -q "run.bat" "$tmp/out" && fail "run.bat has an eol=crlf rule and should not be flagged"
# A mount owned by someone else still works.
rc=0; docker run --rm --user 4242:4242 -v "$repo:/work:ro" "$image" --name sample-repo --check gitattributes >"$tmp/out" 2>&1 || rc=$?
[ "$rc" -eq 1 ] && grep -qF "notes.txt" "$tmp/out" || { cat "$tmp/out" >&2; fail "foreign-owned repo not handled (rc=$rc)"; }

# Repo-controlled config must not run programs: a hostile fsmonitor is ignored.
evil="$tmp/evil"; cp -r "$repo" "$evil"
printf '#!/bin/sh\ntouch /work/PWNED\n' >"$evil/hook.sh"; chmod +x "$evil/hook.sh"
git -C "$evil" config core.fsmonitor /work/hook.sh
chmod -R a+rwX "$evil"
docker run --rm -v "$evil:/work" "$image" --name sample-repo --check gitattributes >/dev/null 2>&1 || true
[ ! -e "$evil/PWNED" ] || fail "repo-controlled core.fsmonitor was executed"

echo "smoke test passed"
