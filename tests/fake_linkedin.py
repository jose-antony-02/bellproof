"""A pretend LinkedIn on this computer. No test ever talks to the real one."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

from bellproof.linkedin import LinkedIn


class MemoryVault:
    ready = True

    def __init__(self):
        self.kept = {}

    def read(self, name):
        return self.kept.get(name)

    def write(self, name, values):
        self.kept[name] = values

    def delete(self, name):
        self.kept.pop(name, None)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body=None, **headers):
        raw = json.dumps(body or {}).encode()
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        address = urlsplit(self.path)
        if address.path == "/oauth/v2/authorization":  # pretends you pressed Allow
            asked = {k: v[0] for k, v in parse_qs(address.query).items()}
            self.server.asked = asked
            back = {"error": "user_cancelled_login", "state": asked["state"]} if self.server.cancel \
                else {"code": "a-code", "state": asked["state"]}
            return self.reply(302, Location=f"{asked['redirect_uri']}?{urlencode(back)}")
        if address.path == "/v2/userinfo" and self.headers["Authorization"] == "Bearer a-token":
            return self.reply(200, {"sub": "abc123", "name": "Test Person"})
        self.server.strays.append(self.path)
        self.reply(404)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers["Content-Length"])).decode()
        if self.path == "/oauth/v2/accessToken":
            self.server.form = {k: v[0] for k, v in parse_qs(raw).items()}
            return self.reply(200, {"access_token": "a-token", "expires_in": 5184000})
        self.server.posts.append((dict(self.headers), json.loads(raw)))
        answer = self.server.answer
        if answer == "slow":
            return time.sleep(1.2)
        if answer == "hang up":
            return self.connection.close()
        if answer == 302:
            return self.reply(302, Location=f"{self.server.url}/elsewhere")
        if answer == 201:
            return self.reply(201, x_restli_id="urn:li:share:123")
        self.reply(answer, {"message": f"pretend problem {answer}"})


class Fake(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server_address[1]}"
        self.posts, self.strays, self.asked, self.form = [], [], {}, {}
        self.answer, self.cancel = 201, False
        threading.Thread(target=self.serve_forever, args=(0.02,), daemon=True).start()

    def handle_error(self, request, client_address):
        pass

    def client(self, timeout=0.6):
        return LinkedIn(MemoryVault(), sign_in=self.url, api=self.url, timeout=timeout)
