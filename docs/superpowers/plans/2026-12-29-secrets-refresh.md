# secrets-refresh Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A tool that copies Infisical secrets into a SOPS dotenv file, one way, and fails when the two are out of lockstep.

**Architecture:** One standard-library Python script. It reads Infisical over its REST API, reads the file with `sops decrypt` into memory, and writes changed values with `sops set --value-stdin` on an encrypted copy that then replaces the file.

**Tech Stack:** Python 3.12+ (stdlib only, `unittest`), `sops` 3.13, `age`, Docker for the image.

**Spec:** `docs/superpowers/specs/2026-12-29-secrets-refresh-design.md`

## Global Constraints

- A secret value is never printed, logged, put on a command line or written to disk unencrypted.
- A name only the SOPS file has is never removed.
- A file with no changed value is not written.
- Exit codes: `0` in lockstep, `1` out of lockstep, `2` could not tell (including usage errors).
- The public repo gets invented names and values only. Never run the tool against a real project or SOPS file; that is the user's to do.
- Runs as a plain script on Windows without Docker, and from the image.
- Work on branch `feat/secrets-refresh`. No AI attribution in commits.

## Review Focus

- The identity can list but not read values (`secretValueHidden`): exit 2, never write the placeholder.
- Infisical answers with no secrets, an error or a redirect: exit 2, file untouched, token not sent onward.
- Values with newlines, literal `\n`, quotes, `$`, `#`, outer spaces, non-ASCII or nothing: round-trip exactly, and a second run reports no difference.
- A name a dotenv file cannot hold (`a-b`, `sops_x`): exit 2, naming it, nothing written.
- The file changes while `apply` runs (a `sops edit`): exit 2, the other edit survives.

---

### Task 1: `check`

**Files:**
- Create: `secrets-refresh/secrets_refresh.py`
- Test: `secrets-refresh/tests/test_secrets_refresh.py`

**Interfaces:**
- CLI: `secrets_refresh.py {check,apply} FILE --url URL --project-id ID [--env prod] [--path /]`
- Credentials from `INFISICAL_UNIVERSAL_AUTH_CLIENT_ID` and `INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET`. Both are removed from the environment given to `sops`.
- Produces: `fetch(url, project_id, env, path, client_id, client_secret) -> dict[str, str]`, `read_file(path: Path) -> dict[str, str]`, `compare(remote, local) -> Diff(added, changed, only_local)` (sorted name lists), `main(argv=None) -> int`, `class CannotTell(Exception)`.

- [ ] **Step 1: Write the test harness and failing tests**

Harness: a fake Infisical (`http.server` on `127.0.0.1`, in a thread) whose secrets, status and `secretValueHidden` each test sets; a throwaway age key from `age-keygen`, or from `SOPS_AGE_KEY_FILE` plus `TEST_AGE_RECIPIENT` when both are set; `make_file(dict) -> Path` using `sops encrypt`; `run(*args) -> (code, output)` capturing stdout and stderr.

```python
def test_in_lockstep(self):
    code, out = self.check(remote={"DEMO_A": "one"}, local={"DEMO_A": "one"})
    self.assertEqual(code, 0)

def test_every_kind_of_difference_fails_and_names_it(self):
    code, out = self.check(remote={"NEW": "v-new", "CHANGED": "v-remote"},
                           local={"CHANGED": "v-local", "EXTRA": "v-extra"})
    self.assertEqual(code, 1)
    for line in ("missing from file: NEW", "differs: CHANGED",
                 "only in file: EXTRA", "OUT OF LOCKSTEP"):
        self.assertIn(line, out)
    for value in ("v-new", "v-remote", "v-local", "v-extra"):
        self.assertNotIn(value, out)

def test_only_in_file_alone_is_out_of_lockstep(self):  # code 1
def test_check_never_writes(self):                     # file bytes identical after a code 1
def test_hidden_values_cannot_tell(self):              # code 2
def test_empty_answer_cannot_tell(self):               # code 2
def test_http_error_cannot_tell(self):                 # 500 whose body holds a value: code 2, value not in output
def test_redirect_is_refused(self):                    # 302 to a second server: code 2, second server got no request
def test_bad_name_cannot_tell(self):                   # "a-b" and "sops_x": code 2, name in output
def test_plain_http_to_a_remote_host_is_refused(self): # --url http://infisical.example.test: code 2
def test_missing_credentials_or_file(self):            # code 2
```

- [ ] **Step 2: Run and see them fail**

Run: `python -m unittest discover -s secrets-refresh/tests -v`
Expected: FAIL, the module does not exist.

- [ ] **Step 3: Implement the interfaces above**

- Login: `POST {url}/api/v1/auth/universal-auth/login` with `{"clientId","clientSecret"}`; use `accessToken` as a Bearer token.
- Read: `GET {url}/api/v4/secrets?projectId&environment&secretPath&viewSecretValue=true&expandSecretReferences=true&includeImports=true`. Take `secrets[].secretKey/secretValue`; entries in `imports[].secrets` sit underneath, a later import over an earlier one, direct secrets over all.
- No redirects, 30 s timeout, `https` only unless the host is `127.0.0.1`, `::1` or `localhost`.
- File: `sops decrypt --input-type dotenv --output-type json`, captured.
- Errors print a fixed message with the HTTP status or `sops` exit code. Never a response body, `sops` output or exception text; any unexpected exception prints its type name and returns 2.

- [ ] **Step 4: Run the tests** (same command). Expected: PASS.
- [ ] **Step 5: Commit** `secrets-refresh: check mode`

### Task 2: `apply`

**Files:**
- Modify: `secrets-refresh/secrets_refresh.py`
- Test: `secrets-refresh/tests/test_secrets_refresh.py`

**Interfaces:**
- Consumes: Task 1.
- Produces: `apply(path: Path, remote: dict[str, str], diff: Diff) -> None`.

- [ ] **Step 1: Write the failing tests**

```python
AWKWARD = {"NL": "line1\nline2", "LITERAL": "back\\nslash", "PUNCT": ' sp "q" $x #h ',
           "UNI": "caf\u00e9", "EMPTY": ""}

def test_apply_adds_and_updates_then_is_in_lockstep(self):  # code 0; "added: NEW", "updated: CHANGED"; values not in output; check gives 0
def test_awkward_values_round_trip(self):                   # read_file(path) == AWKWARD; check gives 0
def test_unchanged_values_keep_their_ciphertext(self):      # the SAME= line is byte-identical
def test_nothing_changed_is_not_written(self):              # bytes and mtime_ns identical, code 0
def test_only_in_file_is_kept_and_still_fails(self):        # code 1, EXTRA still has its value, NEW was added
def test_failed_set_leaves_the_file(self):                  # second `sops set` made to fail: code 2, bytes identical, no temp file
def test_edit_during_apply_survives(self):                  # file rewritten before the swap: code 2, the other edit remains
```

- [ ] **Step 2: Run and see them fail**

Run: `python -m unittest discover -s secrets-refresh/tests -v`
Expected: the new tests FAIL.

- [ ] **Step 3: Implement `apply`**

Copy the encrypted file to a temp file in the same folder. For each added or changed name run `sops set --input-type dotenv --output-type dotenv --value-stdin TMP '["NAME"]'` with `json.dumps(value)` on stdin. Decrypt the copy and require it to equal the old values updated by `remote`. Require the original's bytes to be what they were at the start, then `os.replace`. Always remove the temp file.

- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `secrets-refresh: apply mode`

### Task 3: Image and docs

**Files:**
- Create: `secrets-refresh/Dockerfile`, `secrets-refresh/smoke-test.sh` (executable in git), `secrets-refresh/README.md`
- Modify: `README.md` (Tools table), `AGENTS.md` (a `secrets-refresh` section)

**Interfaces:**
- Consumes: the CLI and tests from Tasks 1 and 2.
- Produces: an image with entrypoint `secrets-refresh`.

- [ ] **Step 1: Write `smoke-test.sh IMAGE`**

Make a throwaway key with `age-keygen` in a pinned Alpine container. Run the unit tests in the image (`--entrypoint python3`, tests mounted read-only, the key and `TEST_AGE_RECIPIENT` passed in). Then through the entrypoint: no arguments exits 2, and an unreachable `--url http://127.0.0.1:1` exits 2.

- [ ] **Step 2: Write the `Dockerfile`**

Follow `pin-check/Dockerfile`: `python:3.13-slim-trixie`, non-root, labels. Copy `sops` from `ghcr.io/getsops/sops`, pinned by `ARG SOPS_VERSION=3.13.3` with its `# renovate:` line. Confirm the tag and the binary's path in that image before relying on them.

- [ ] **Step 3: Write the docs**

README: what it does, the three exit codes, running as a script (with `sops exec-env <identity>.sops.env` supplying the credentials, placeholders only) and from the image (writable mount, key mounted read-only), that `apply` overwrites SOPS-only edits, and that an error appears only when something runs the tool. AGENTS.md: the Global Constraints as rules for later changes, and the two test commands.

- [ ] **Step 4: Verify**

No Docker on this PC: run the unit tests locally, then `linux_run.py docker --src . -- build secrets-refresh`. The full smoke test runs in CI.
Expected: tests PASS, image builds, CI job for `secrets-refresh` green.

- [ ] **Step 5: Commit** `secrets-refresh: image and docs`

## Not proven until the user runs it

The API paths come from current Infisical docs, not from a call to the user's server. Run `check` there first.
