#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)

# Build checks for the image: usage docs-lint/smoke-test.sh [image]
set -euo pipefail

image="${1:-tooling-docs-lint:dev}"
here="$(cd "$(dirname "$0")" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# Run in a read-only mount of a directory.
lint() {
  local dir="$1"; shift
  docker run --rm -v "$dir:/work:ro" "$image" "$@"
}
fail() { echo "FAIL: $*" >&2; exit 1; }

expect_pass() { # dir args...
  local dir="$1"; shift
  lint "$dir" "$@" >"$tmp/out" 2>&1 || { cat "$tmp/out" >&2; fail "expected a pass: $dir $*"; }
}
expect_fail() { # dir expected-text args...
  local dir="$1" want="$2"; shift 2
  local rc=0
  lint "$dir" "$@" >"$tmp/out" 2>&1 || rc=$?
  [ "$rc" -eq 1 ] || { cat "$tmp/out" >&2; fail "expected exit 1, got $rc: $dir $*"; }
  grep -qF -- "$want" "$tmp/out" || { cat "$tmp/out" >&2; fail "expected '$want' in output: $dir $*"; }
}

good="$here/examples/good"
bad="$here/examples/bad"

# Clean fixtures pass, with and without JSON.
mkdir "$tmp/sym"; cp -r "$good/." "$tmp/sym/"; ln -s /etc/passwd "$tmp/sym/leak.md"
expect_pass "$tmp/sym"   # symlink out of the tree is ignored
expect_pass "$good"
expect_pass "$good" --check links,empty,ips,macs,wikilinks --ip-all-files
lint "$good" --json >"$tmp/out"; grep -q '"ok": true' "$tmp/out" || fail "--json did not report ok"

# Each bad fixture fails with a readable file:line message.
expect_fail "$bad/broken-link"   "index.md:3: [links] broken link: nowhere.md"
expect_fail "$bad/broken-anchor" "index.md:3: [links] broken anchor: other.md#no-such-heading"
expect_fail "$bad/empty"         "blank.md:1: [empty] file is empty"
expect_fail "$bad/empty"         "title-only.md:1: [empty] file has only a title"
expect_fail "$bad/public-ip"     "index.md:3: [ips] public IP 11.22.33.44"
expect_fail "$bad/mac"           "index.md:3: [macs] MAC address 3a:5c:7e:11:22:33" --check macs
expect_pass "$bad/mac"           # macs is opt-in
expect_fail "$bad/wikilink"      "index.md:3: [wikilinks] wikilink [[Another Page]]" --check wikilinks
expect_pass "$bad/wikilink"      # wikilinks is opt-in
expect_pass "$bad/ip-in-config"  # Markdown only by default
expect_fail "$bad/ip-in-config"  "config.yml:1: [ips] public IP 11.22.33.44" --ip-all-files
expect_pass "$bad/ip-in-config"  --ip-all-files --exclude "config.yml"
expect_fail "$bad/public-ip"     '"check": "ips"' --json

# --skip and the allowlist option work.
expect_pass "$bad/public-ip" --skip ips
printf '11.22.33.44\n' >"$tmp/allow"
docker run --rm -v "$bad/public-ip:/work:ro" -v "$tmp/allow:/allow:ro" "$image" --allowlist /allow >/dev/null \
  || fail "allowlist option did not suppress the finding"

# Unknown check is a usage error (exit 2).
rc=0; lint "$good" --check nope >/dev/null 2>&1 || rc=$?
[ "$rc" -eq 2 ] || fail "unknown check should exit 2, got $rc"

# Freshness needs git history: build a throwaway repo with an old commit.
repo="$tmp/repo"
cp -r "$good" "$repo"
git -C "$repo" init -q -b main
git -C "$repo" add -A
GIT_AUTHOR_DATE="2020-01-01T12:00:00Z" GIT_COMMITTER_DATE="2020-01-01T12:00:00Z" \
  git -C "$repo" -c user.name=test -c user.email=test@example.invalid commit -q -m "old"
expect_fail "$repo" "[freshness] last touched 2020-01-01" --check freshness
expect_pass "$repo" --check freshness --today 2020-06-01
expect_pass "$repo"   # not part of the default checks

# A repo owned by someone else (the container user is 1000) still works.
chmod -R a+rX "$repo"
rc=0; docker run --rm --user 4242:4242 -v "$repo:/work:ro" "$image" --check freshness >"$tmp/out" 2>&1 || rc=$?
[ "$rc" -eq 1 ] && grep -qF "[freshness]" "$tmp/out" || { cat "$tmp/out" >&2; fail "foreign-owned repo not handled"; }

# A shallow clone is skipped with a warning, not mis-dated.
shallow="$tmp/shallow"
git clone -q --depth 1 "file://$repo" "$shallow" 2>/dev/null
rc=0; lint "$shallow" --check freshness >"$tmp/out" 2>&1 || rc=$?
[ "$rc" -eq 2 ] && grep -qi "shallow" "$tmp/out" || { cat "$tmp/out" >&2; fail "shallow clone not reported (rc=$rc)"; }
rc=0; lint "$shallow" --check freshness,links >"$tmp/out" 2>&1 || rc=$?
[ "$rc" -eq 0 ] && grep -qi "shallow" "$tmp/out" || { cat "$tmp/out" >&2; fail "shallow should skip, not fail, alongside other checks"; }

# The mount is untouched.
[ -z "$(git -C "$repo" status --porcelain)" ] || fail "docs-lint changed the repository"

echo "smoke test passed"
