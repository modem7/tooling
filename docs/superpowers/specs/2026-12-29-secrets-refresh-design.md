# secrets-refresh: keep a SOPS fallback file matched to Infisical

## Intent

Infisical holds the main copy of a project's secrets. A SOPS file in the project's repo is the fallback for when Infisical cannot be reached. Today each change is copied into that file by hand, so the fallback goes stale. This tool does the copy.

## Goals

- Copy added and changed secrets from one Infisical project environment into one SOPS dotenv file.
- A check mode that says whether they differ and writes nothing.
- Being out of lockstep is an error that the user sees, never only a log line.
- Run unattended.

## Non-goals

- Writing to Infisical. The copy is one way.
- Committing, pushing or opening PRs. The project's existing sync does that.
- Deleting from the SOPS file.

## Anti-goals

Any of these is a failure, even if the copy works:

- A secret value printed, logged, put on a command line or written to disk unencrypted.
- A name that only the SOPS file has being removed.
- The file being damaged or emptied when Infisical is unreachable or answers with nothing.
- The file changing when no value changed.

## Behaviour

- Output is variable names and counts only, never values.
- Out of lockstep means any of: a name only Infisical has, a name only the SOPS file has, or a value that differs. Each is listed by name and ends in a non-zero exit.
- Names found only in the SOPS file are kept, and stay an error until the user adds them to Infisical or removes them from the file. A refresh that leaves one behind also fails.
- A change made only in the SOPS file, to a name Infisical also has, is overwritten by Infisical's value.
- Unchanged values keep their ciphertext, so the diff shows which secrets changed.
- If the login or the read fails, the file is left alone and the tool exits with a failure.
- Exit codes differ for "same", "different" and "could not tell". "Could not tell" is an error too.

## Constraints

- The repo is public: code, docs and tests use invented names and values only.
- It must run as a plain script on a machine without Docker (Windows included), as well as from an image like the other tools.
- It reads Infisical as a read-only machine identity, with the credentials taken from the environment.
- The age private key stays where SOPS already finds it.

## Approaches

| Approach | Trade-off |
|---|---|
| One-way refresh of changed values (picked) | Small and safe. Edits made only in the SOPS file are lost. |
| Two-way sync | No lost edits, but needs write access to Infisical, stored state and a rule for conflicts. |
| Re-create the whole SOPS file from an Infisical export | Least code, but every ciphertext changes, names only in the file are dropped, and plaintext passes through a pipe. |

One way was picked: it matches which store is the main one.

## Outside this repo

Each needs its own change, after a release of the tool:

- Run it before the existing SOPS file sync, at session start and end, and show its failure in the session. The error can only appear when something runs the tool.
- Update the project's Infisical doc and the secrets runbook, which describe the copy by hand.

## Left to the builder

- Language, how Infisical is read, how single values are written with SOPS, option names and exit codes.
