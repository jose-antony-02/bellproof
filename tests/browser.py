"""A tiny browser for tests: it keeps its cookie and its page token."""

import http.client
import json


class Browser:
    def __init__(self, server):
        self.host = server.url.removeprefix("http://")
        self.address = server.server_address[0]
        self.port = server.server_address[1]
        self.cookie = self.token = ""

    def ask(self, method, path, body=None, **headers):
        line = http.client.HTTPConnection(self.address, self.port, timeout=10)
        given = {"Host": self.host, "Cookie": self.cookie}
        if method == "POST":
            given |= {"Origin": f"http://{self.host}", "Content-Type": "application/json", "X-Bellproof": self.token}
        given |= {name.replace("_", "-"): value for name, value in headers.items()}
        line.request(method, path, None if body is None else json.dumps(body),
                     {k: v for k, v in given.items() if v is not None})
        reply = line.getresponse()
        raw = reply.read()
        line.close()
        self.headers = reply.headers
        if reply.getheader("Set-Cookie"):
            self.cookie = reply.getheader("Set-Cookie").split(";")[0]
        return reply.status, json.loads(raw) if raw[:1] == b"{" else raw

    def open(self, ticket):
        status, _ = self.ask("GET", f"/open?t={ticket}")
        if status == 303:
            self.token = self.ask("GET", "/api/me")[1]["token"]
        return status
