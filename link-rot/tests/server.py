# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
"""Fictional test server for the link-rot smoke test. Listens on 127.0.0.1:8080."""
import http.server
import threading
import time

flaky_seen = {}
lock = threading.Lock()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args):
        pass

    def reply(self, code, location=None, extra=None):
        self.send_response(code)
        if location:
            self.send_header("Location", location)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def handle_any(self):
        path = self.path.split("?")[0]
        head = self.command == "HEAD"
        if path == "/ok":
            return self.reply(200)
        if path == "/missing":
            return self.reply(404)
        if path == "/gone":
            return self.reply(410)
        if path == "/boom":
            return self.reply(500)
        if path == "/forbidden":
            return self.reply(403)
        if path == "/limited":
            return self.reply(429, extra={"Retry-After": "0"})
        if path == "/moved":
            return self.reply(301, "/ok")
        if path == "/moved308":
            return self.reply(308, "/ok")
        if path == "/temp":
            return self.reply(302, "/ok")
        if path == "/moved-to-missing":
            return self.reply(301, "/missing")
        if path == "/loop":
            return self.reply(302, "/loop")
        if path == "/slow":
            time.sleep(3)
            return self.reply(200)
        if path == "/no-head":
            return self.reply(405 if head else 200)
        if path == "/flaky":
            with lock:
                n = flaky_seen[path] = flaky_seen.get(path, 0) + 1
            return self.reply(503 if n == 1 else 200)
        if path == "/to-private":
            return self.reply(302, "http://10.0.0.1/secret")
        if path == "/to-metadata":
            return self.reply(302, "http://169.254.169.254/latest/meta-data/")
        if path == "/to-loopback6":
            return self.reply(301, "http://[::1]:8080/ok")
        if path == "/plain":
            # no cookies, no credentials, a plain User-Agent
            bad = self.headers.get("Cookie") or self.headers.get("Authorization") \
                or not (self.headers.get("User-Agent") or "").startswith("link-rot/")
            return self.reply(400 if bad else 200)
        return self.reply(404)

    do_GET = do_HEAD = handle_any


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True


if __name__ == "__main__":
    Server(("127.0.0.1", 8080), Handler).serve_forever()
