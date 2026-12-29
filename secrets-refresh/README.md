# secrets-refresh

Keeps a SOPS dotenv file matched to one Infisical project environment, so the file is a usable fallback when Infisical cannot be reached. It copies one way, from Infisical to the file, and fails when the two are out of lockstep. It prints names, never values.

## Modes

- `check` compares and writes nothing.
- `apply` sets the added and changed values in the file, then reports what is left.

| Exit code | Meaning |
| --- | --- |
| 0 | In lockstep |
| 1 | Out of lockstep: each name is listed |
| 2 | Could not check: Infisical unreachable, login refused, values hidden, `sops` failed or a usage error |

Treat both 1 and 2 as errors. The tool only reports when something runs it.

## What it does and does not change

- A name only in the file is kept, and stays an error until you add it to Infisical or remove it with `sops edit`.
- A value changed only in the file is **overwritten** by Infisical's on the next `apply`. Change secrets in Infisical.
- Unchanged values keep their ciphertext, so a diff shows which secrets changed.
- A name that the file's SOPS rules would leave in clear (by default, one ending `_unencrypted`) is refused, and nothing is written.
- A value that still holds `${NAME}` is taken as a reference Infisical could not resolve: exit 2, nothing written. A secret that really contains that text cannot be used with this tool.
- It does not commit or push.

## What it needs

- A machine identity (Universal Auth) with read access to the project, in `INFISICAL_UNIVERSAL_AUTH_CLIENT_ID` and `INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET`. Keep them in their own SOPS file.
- That identity must be able to list and read the folder and every folder it imports from. Infisical leaves out what it cannot see, without saying so, which can look like "in lockstep" or "only in file". Check this before removing an "only in file" name.
- The age private key, where `sops` normally finds it (`SOPS_AGE_KEY_FILE`).
- An `https` address for Infisical. Redirects and proxy variables are ignored.

## Run it as a script

Needs Python 3.12 or later and `sops` 3.11 or later.

```sh
sops exec-env identity.sops.env \
  'python3 secrets_refresh.py apply app.sops.env --url https://infisical.example.com --project-id PROJECT_ID'
```

Options: `--env` (default `prod`) and `--path` (default `/`).

## Run it from the image

`apply` writes to the mounted folder, so run as your own user. The key is mounted read-only.

```sh
sops exec-env identity.sops.env 'docker run --rm --user "$(id -u):$(id -g)" \
  -v "$PWD:/work" -v "$SOPS_AGE_KEY_FILE:/key.txt:ro" -e SOPS_AGE_KEY_FILE=/key.txt \
  -e INFISICAL_UNIVERSAL_AUTH_CLIENT_ID -e INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET \
  ghcr.io/modem7/tooling-secrets-refresh \
  apply app.sops.env --url https://infisical.example.com --project-id PROJECT_ID'
```

## Test

```sh
python3 -m unittest discover -s secrets-refresh/tests    # needs sops and age-keygen
docker build -t tooling-secrets-refresh:dev secrets-refresh && secrets-refresh/smoke-test.sh tooling-secrets-refresh:dev
```
