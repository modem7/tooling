#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Keep a SOPS dotenv file matched to Infisical, one way. Never prints a value.

Exit codes: 0 in lockstep, 1 out of lockstep, 2 could not tell.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import NamedTuple

CREDENTIALS = ("INFISICAL_UNIVERSAL_AUTH_CLIENT_ID", "INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET")
DOTENV = ["--input-type", "dotenv"]
NAME = re.compile(r"(?!sops_)[A-Za-z_][A-Za-z0-9_]*")
# Infisical can answer 200 with a reference it could not resolve still in the value.
REFERENCE = re.compile(r"\$\{[A-Za-z0-9_.-]+\}")
LOCAL_HOSTS = ("127.0.0.1", "::1", "localhost")


class CannotTell(Exception):
    """Carries a message that is safe to print."""


class Diff(NamedTuple):
    added: list
    changed: list
    only_local: list


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would send the token on to wherever it points."""

    def redirect_request(self, *args, **kwargs):
        return None


def request(url, data=None, token=None):
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(data).encode()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    # No proxies from the environment: the credentials go to the named host only.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    try:
        with opener.open(urllib.request.Request(url, data, headers), timeout=30) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as error:
        raise CannotTell(f"Infisical answered HTTP {error.code}") from None
    except OSError:
        raise CannotTell("Infisical cannot be reached") from None


def fetch(url, project_id, env, path, client_id, client_secret):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in LOCAL_HOSTS):
        raise CannotTell("--url must use https")
    base = url.rstrip("/")
    token = request(
        f"{base}/api/v1/auth/universal-auth/login",
        {"clientId": client_id, "clientSecret": client_secret},
    )["accessToken"]
    query = urllib.parse.urlencode(
        {
            "projectId": project_id,
            "environment": env,
            "secretPath": path,
            "viewSecretValue": "true",
            "expandSecretReferences": "true",
            "includeImports": "true",
        }
    )
    answer = request(f"{base}/api/v4/secrets?{query}", token=token)
    # Imports sit underneath: a later one over an earlier one, direct secrets over all.
    listed = [s for group in answer.get("imports", []) for s in group["secrets"]]
    listed += answer["secrets"]
    secrets = {}
    for secret in listed:
        name = secret["secretKey"]
        if secret.get("secretValueHidden"):
            raise CannotTell(f"this identity cannot read values (first hidden: {name})")
        if not NAME.fullmatch(name):
            raise CannotTell(f"a SOPS dotenv file cannot hold the name {name!r}")
        secrets[name] = secret["secretValue"]
    for name, value in secrets.items():
        if REFERENCE.search(value):
            raise CannotTell(f"unresolved reference in {name}: fix it in Infisical")
    if not secrets:
        raise CannotTell("Infisical listed no secrets: check the project, environment and path")
    return secrets


def sops(args, data=b""):
    env = {k: v for k, v in os.environ.items() if k not in CREDENTIALS}
    try:
        done = subprocess.run(["sops", *args], input=data, capture_output=True, env=env, timeout=60)
    except FileNotFoundError:
        raise CannotTell("sops is not installed") from None
    except subprocess.TimeoutExpired:
        raise CannotTell(f"sops {args[0]} timed out") from None
    if done.returncode:
        # Its output is not repeated: it can quote what it was given.
        raise CannotTell(f"sops {args[0]} failed with exit code {done.returncode}")
    return done.stdout


def read_file(path):
    if not Path(path).is_file():
        raise CannotTell(f"no such file: {path}")
    return json.loads(sops(["decrypt", *DOTENV, "--output-type", "json", str(path)]))


def compare(remote, local):
    return Diff(
        added=sorted(remote.keys() - local.keys()),
        changed=sorted(k for k in remote.keys() & local.keys() if remote[k] != local[k]),
        only_local=sorted(local.keys() - remote.keys()),
    )


def set_value(file, name, value):
    sops(
        ["set", *DOTENV, "--output-type", "dotenv", "--value-stdin", str(file), json.dumps([name])],
        json.dumps(value).encode(),
    )


def require_encrypted(file, names):
    """Refuse a name that the file's SOPS rules leave in clear, such as *_unencrypted.

    Called on placeholders, so that no real value is written before this has passed.
    """
    lines = file.read_bytes().split(b"\n")
    values = dict(line.split(b"=", 1) for line in lines if b"=" in line)
    clear = [name for name in names if not values[name.encode()].startswith(b"ENC[")]
    if clear:
        raise CannotTell(
            f"SOPS would not encrypt {', '.join(clear)}, so nothing was changed: "
            "rename it, or change the file's SOPS rules"
        )


def apply(path, remote, diff, local, original):
    """Set the added and changed values on an encrypted copy, then swap it in.

    `local` and `original` are what the file held when it was compared.
    """
    path = Path(path).resolve()
    names = diff.added + diff.changed
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".secrets-refresh-", suffix=".sops.env")
    os.close(handle)
    temp = Path(temp)
    try:
        temp.write_bytes(original)
        shutil.copymode(path, temp)
        for name in names:
            set_value(temp, name, "placeholder")
        require_encrypted(temp, names)
        for name in names:
            set_value(temp, name, remote[name])
        if read_file(temp) != {**local, **{name: remote[name] for name in names}}:
            raise CannotTell("the new file did not read back as expected, so nothing was changed")
        if path.read_bytes() != original:
            raise CannotTell("the file changed while this ran, so nothing was changed: run again")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def report(found):
    for label, names in found:
        for name in names:
            print(f"{label}: {name}")


def verdict(found):
    """Print the last line and return the exit code."""
    count = sum(len(names) for _, names in found)
    if count:
        print(f"secrets-refresh: OUT OF LOCKSTEP ({count} names)", file=sys.stderr)
        return 1
    print("secrets-refresh: in lockstep")
    return 0


def run(args):
    credentials = [os.environ.get(name) for name in CREDENTIALS]
    for name, value in zip(CREDENTIALS, credentials):
        if not value:
            raise CannotTell(f"{name} is not set")
    original = args.file.read_bytes() if args.file.is_file() else b""
    local = read_file(args.file)
    remote = fetch(args.url, args.project_id, args.env, args.path, *credentials)
    diff = compare(remote, local)
    only = ("only in file", diff.only_local)
    if args.mode == "check":
        found = [("missing from file", diff.added), ("differs", diff.changed), only]
        report(found)
        return verdict(found)
    if diff.added or diff.changed:
        apply(args.file, remote, diff, local, original)
    report([("added", diff.added), ("updated", diff.changed), only])
    return verdict([only])


def main(argv=None):
    parser = argparse.ArgumentParser(prog="secrets-refresh", description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=["check", "apply"])
    parser.add_argument("file", type=Path, help="the SOPS dotenv file")
    parser.add_argument("--url", required=True, help="the Infisical address")
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--env", default="prod", help="environment slug (default: prod)")
    parser.add_argument("--path", default="/", help="folder in the project (default: /)")
    args = parser.parse_args(argv)
    try:
        return run(args)
    except CannotTell as error:
        problem = str(error)
    except Exception as error:  # the text of an unexpected error could hold a value
        problem = f"unexpected {type(error).__name__}"
    print(f"secrets-refresh: COULD NOT CHECK: {problem}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
