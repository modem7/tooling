# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Behaviour tests. Every name and value is invented; the age key is a throwaway.

Needs sops, and age-keygen unless SOPS_AGE_KEY_FILE and TEST_AGE_RECIPIENT are set.
"""

import contextlib
import http.server
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import secrets_refresh  # noqa: E402

CLIENT_ID, CLIENT_SECRET, TOKEN = "demo-id", "demo-client-secret", "demo-access-token"


class Fake(http.server.ThreadingHTTPServer):
    """An Infisical with just the two calls the tool makes."""

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.reset()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def reset(self):
        self.secrets, self.imports, self.status = {}, [], 200
        self.hidden, self.redirect, self.seen = False, None, []

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"


def listed(secrets, hidden=False):
    return [
        {
            "secretKey": k,
            "secretValue": "<hidden-by-infisical>" if hidden else v,
            "secretValueHidden": hidden,
        }
        for k, v in secrets.items()
    ]


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        self.server.seen.append(self.path)
        sent = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if sent != {"clientId": CLIENT_ID, "clientSecret": CLIENT_SECRET}:
            return self.reply(401, {})
        self.reply(200, {"accessToken": TOKEN})

    def do_GET(self):
        self.server.seen.append(self.path)
        if self.server.redirect:
            self.send_response(302)
            self.send_header("Location", self.server.redirect + self.path)
            self.end_headers()
            return
        path = urllib.parse.urlsplit(self.path).path
        if path != "/api/v4/secrets" or self.headers["Authorization"] != f"Bearer {TOKEN}":
            return self.reply(404, {})
        body = {
            "secrets": listed(self.server.secrets, self.server.hidden),
            "imports": [{"secrets": listed(s)} for s in self.server.imports],
        }
        self.reply(self.server.status, body)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        key = os.environ.get("SOPS_AGE_KEY_FILE")
        recipient = os.environ.get("TEST_AGE_RECIPIENT")
        if not (key and recipient):
            key = str(Path(cls.dir.name) / "key.txt")
            subprocess.run(["age-keygen", "-o", key], check=True, capture_output=True)
            recipient = subprocess.run(
                ["age-keygen", "-y", key], check=True, capture_output=True, text=True
            ).stdout.strip()
        cls.recipient = recipient
        cls.env = mock.patch.dict(
            os.environ,
            {
                "SOPS_AGE_KEY_FILE": key,
                "INFISICAL_UNIVERSAL_AUTH_CLIENT_ID": CLIENT_ID,
                "INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET": CLIENT_SECRET,
            },
        )
        cls.env.start()
        cls.fake = Fake()

    @classmethod
    def tearDownClass(cls):
        cls.fake.shutdown()
        cls.fake.server_close()
        cls.env.stop()
        cls.dir.cleanup()

    def setUp(self):
        self.fake.reset()
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.file = Path(self.work.name) / "demo.sops.env"

    def make_file(self, values):
        """Write an encrypted dotenv file, one value at a time so any value fits."""
        plain = "SEED=seed\n"
        made = subprocess.run(
            ["sops", "encrypt", "--age", self.recipient, "--input-type", "dotenv",
             "--output-type", "dotenv", "--filename-override", "demo.sops.env"],
            input=plain.encode(), check=True, capture_output=True,
        )
        self.file.write_bytes(made.stdout)
        for name, value in values.items():
            subprocess.run(
                ["sops", "set", "--input-type", "dotenv", "--output-type", "dotenv",
                 "--value-stdin", str(self.file), json.dumps([name])],
                input=json.dumps(value).encode(), check=True, capture_output=True,
            )
        subprocess.run(
            ["sops", "unset", "--input-type", "dotenv", "--output-type", "dotenv",
             str(self.file), '["SEED"]'],
            check=True, capture_output=True,
        )
        return self.file

    def run_tool(self, mode, *extra, url=None, file=None):
        out = io.StringIO()
        argv = [mode, str(file or self.file), "--url", url or self.fake.url,
                "--project-id", "demo-project", *extra]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                code = secrets_refresh.main(argv)
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue()

    def check(self, remote, local):
        self.make_file(local)
        self.fake.secrets = remote
        return self.run_tool("check")


class CheckTests(Base):
    def test_in_lockstep(self):
        code, out = self.check(remote={"DEMO_A": "one"}, local={"DEMO_A": "one"})
        self.assertEqual(code, 0, out)

    def test_every_kind_of_difference_fails_and_names_it(self):
        code, out = self.check(
            remote={"NEW": "v-new", "CHANGED": "v-remote"},
            local={"CHANGED": "v-local", "EXTRA": "v-extra"},
        )
        self.assertEqual(code, 1, out)
        for line in ("missing from file: NEW", "differs: CHANGED",
                     "only in file: EXTRA", "OUT OF LOCKSTEP"):
            self.assertIn(line, out)
        for value in ("v-new", "v-remote", "v-local", "v-extra"):
            self.assertNotIn(value, out)

    def test_only_in_file_alone_is_out_of_lockstep(self):
        code, out = self.check(remote={"A": "1"}, local={"A": "1", "EXTRA": "2"})
        self.assertEqual(code, 1, out)

    def test_check_never_writes(self):
        self.make_file({"A": "old"})
        before = self.file.read_bytes()
        self.fake.secrets = {"A": "new"}
        self.assertEqual(self.run_tool("check")[0], 1)
        self.assertEqual(self.file.read_bytes(), before)

    def test_direct_secrets_win_over_imports(self):
        self.make_file({"A": "direct", "B": "later"})
        self.fake.secrets = {"A": "direct"}
        self.fake.imports = [{"A": "imported", "B": "earlier"}, {"B": "later"}]
        code, out = self.run_tool("check")
        self.assertEqual(code, 0, out)

    def test_hidden_values_cannot_tell(self):
        self.fake.hidden = True
        code, out = self.check(remote={"A": "1"}, local={"A": "1"})
        self.assertEqual(code, 2, out)
        self.assertIn("cannot read values", out)

    def test_empty_answer_cannot_tell(self):
        code, out = self.check(remote={}, local={"A": "1"})
        self.assertEqual(code, 2, out)
        self.assertIn("no secrets", out)

    def test_http_error_cannot_tell(self):
        self.fake.status = 500
        code, out = self.check(remote={"A": "v-in-error-body"}, local={"A": "1"})
        self.assertEqual(code, 2, out)
        self.assertIn("500", out)
        self.assertNotIn("v-in-error-body", out)

    def test_redirect_is_refused(self):
        other = Fake()
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)
        self.fake.redirect = other.url
        code, out = self.check(remote={"A": "1"}, local={"A": "1"})
        self.assertEqual(code, 2, out)
        self.assertEqual(other.seen, [])

    def test_unresolved_reference_cannot_tell(self):
        self.make_file({"A": "good"})
        before = self.file.read_bytes()
        for value in ("${MISSING}", "x-${prod.folder.KEY}-y"):
            self.fake.secrets = {"A": value}
            code, out = self.run_tool("apply")
            self.assertEqual(code, 2, out)
            self.assertIn("unresolved reference in A", out)
            self.assertEqual(self.file.read_bytes(), before)

    def test_other_dollar_braces_are_ordinary_values(self):
        code, out = self.check(remote={"A": "${X:-y} ${"}, local={"A": "${X:-y} ${"})
        self.assertEqual(code, 0, out)

    def test_unreachable_infisical_cannot_tell(self):
        closed = Fake()
        url = closed.url
        closed.shutdown()
        closed.server_close()
        self.make_file({"A": "1"})
        code, out = self.run_tool("check", url=url)
        self.assertEqual(code, 2, out)
        self.assertIn("cannot be reached", out)

    def test_bad_name_cannot_tell(self):
        self.make_file({"A": "1"})
        for name in ("a-b", "sops_x"):
            self.fake.secrets = {name: "1"}
            code, out = self.run_tool("check")
            self.assertEqual(code, 2, out)
            self.assertIn(name, out)

    def test_plain_http_to_a_remote_host_is_refused(self):
        self.make_file({"A": "1"})
        code, out = self.run_tool("check", url="http://infisical.example.test")
        self.assertEqual(code, 2, out)
        self.assertIn("https", out)

    def test_missing_credentials_or_file(self):
        self.make_file({"A": "1"})
        self.assertEqual(self.run_tool("check", file=self.file.with_name("none.env"))[0], 2)
        with mock.patch.dict(os.environ, {"INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET": ""}):
            code, out = self.run_tool("check")
        self.assertEqual(code, 2, out)
        self.assertIn("INFISICAL_UNIVERSAL_AUTH_CLIENT_SECRET", out)


AWKWARD = {"NL": "line1\nline2", "LITERAL": "back\\nslash", "PUNCT": ' sp "q" $x #h ',
           "UNI": "caf\u00e9", "EMPTY": ""}


class ApplyTests(Base):
    def apply(self, remote, local):
        self.make_file(local)
        self.fake.secrets = remote
        return self.run_tool("apply")

    def line(self, name):
        return next(x for x in self.file.read_bytes().split(b"\n") if x.startswith(name + b"="))

    def test_apply_adds_and_updates_then_is_in_lockstep(self):
        code, out = self.apply(remote={"NEW": "v-new", "CHANGED": "v-remote"},
                               local={"CHANGED": "v-local"})
        self.assertEqual(code, 0, out)
        self.assertIn("added: NEW", out)
        self.assertIn("updated: CHANGED", out)
        self.assertNotIn("v-new", out)
        self.assertNotIn("v-remote", out)
        self.assertEqual(self.run_tool("check")[0], 0)

    def test_awkward_values_round_trip(self):
        code, out = self.apply(remote=AWKWARD, local={"NL": "old"})
        self.assertEqual(code, 0, out)
        self.assertEqual(secrets_refresh.read_file(self.file), AWKWARD)
        self.assertEqual(self.run_tool("check")[0], 0)

    def test_unchanged_values_keep_their_ciphertext(self):
        self.make_file({"SAME": "s", "CHANGED": "old"})
        before = self.line(b"SAME")
        self.fake.secrets = {"SAME": "s", "CHANGED": "new"}
        self.assertEqual(self.run_tool("apply")[0], 0)
        self.assertEqual(self.line(b"SAME"), before)

    def test_nothing_changed_is_not_written(self):
        self.make_file({"A": "1"})
        before = self.file.read_bytes(), self.file.stat().st_mtime_ns
        self.fake.secrets = {"A": "1"}
        self.assertEqual(self.run_tool("apply")[0], 0)
        self.assertEqual((self.file.read_bytes(), self.file.stat().st_mtime_ns), before)

    def test_only_in_file_is_kept_and_still_fails(self):
        code, out = self.apply(remote={"NEW": "n"}, local={"EXTRA": "e"})
        self.assertEqual(code, 1, out)
        self.assertIn("only in file: EXTRA", out)
        self.assertEqual(secrets_refresh.read_file(self.file), {"EXTRA": "e", "NEW": "n"})

    def test_failed_set_leaves_the_file(self):
        self.make_file({"A": "old", "B": "old"})
        before = self.file.read_bytes()
        self.fake.secrets = {"A": "new", "B": "new"}
        real, calls = secrets_refresh.sops, []

        def second_set_fails(args, data=b""):
            calls.append(args[0])
            if calls.count("set") == 2:
                raise secrets_refresh.CannotTell("sops set failed with exit code 1")
            return real(args, data)

        with mock.patch.object(secrets_refresh, "sops", second_set_fails):
            code, out = self.run_tool("apply")
        self.assertEqual(code, 2, out)
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual(os.listdir(self.work.name), [self.file.name])

    def test_edit_during_apply_survives(self):
        self.make_file({"A": "old"})
        self.fake.secrets = {"A": "new"}
        real = secrets_refresh.sops

        def edited_meanwhile(args, data=b""):
            if args[0] == "set":
                self.file.write_bytes(b"someone else's edit\n")
            return real(args, data)

        with mock.patch.object(secrets_refresh, "sops", edited_meanwhile):
            code, out = self.run_tool("apply")
        self.assertEqual(code, 2, out)
        self.assertEqual(self.file.read_bytes(), b"someone else's edit\n")
        self.assertEqual(os.listdir(self.work.name), [self.file.name])

    def test_edit_while_infisical_is_read_survives(self):
        self.make_file({"A": "old"})
        self.fake.secrets = {"A": "new"}
        real = secrets_refresh.fetch

        def edited_meanwhile(*args):
            self.file.write_bytes(b"someone else's edit\n")
            return real(*args)

        with mock.patch.object(secrets_refresh, "fetch", edited_meanwhile):
            code, out = self.run_tool("apply")
        self.assertEqual(code, 2, out)
        self.assertEqual(self.file.read_bytes(), b"someone else's edit\n")

    def test_a_value_sops_would_leave_in_clear_is_never_written(self):
        self.make_file({"A": "1"})
        before = self.file.read_bytes()
        self.fake.secrets = {"A": "1", "TOKEN_unencrypted": "v-must-stay-secret"}
        real, seen = secrets_refresh.sops, []

        def watched(args, data=b""):
            result = real(args, data)
            seen.extend(f.read_bytes() for f in Path(self.work.name).iterdir())
            return result

        with mock.patch.object(secrets_refresh, "sops", watched):
            code, out = self.run_tool("apply")
        self.assertEqual(code, 2, out)
        self.assertIn("TOKEN_unencrypted", out)
        self.assertNotIn("v-must-stay-secret", out)
        self.assertEqual(self.file.read_bytes(), before)
        self.assertFalse([d for d in seen if b"v-must-stay-secret" in d])


if __name__ == "__main__":
    unittest.main()
