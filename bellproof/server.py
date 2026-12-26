"""The small web server behind the page. Standard library only.

Who may talk to it:
- It listens on this computer only (127.0.0.1).
- Every request needs a session cookie. The laptop gets one from the start command.
- The Host header must be our own address, so another site cannot point its name at us.
- Every change needs our Origin and a token only our own page can read (stops other sites).
"""

import hashlib
import hmac
import json
import re
import secrets
import socket
import sys
import time
import traceback
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from .jobs import Busy
from .store import Refused

PORT = 8750
WEB = Path(__file__).parent / "web"
COOKIE = "bellproof"
MAX_BODY = 200_000
SESSION_DAYS = 90
TICKET_SECONDS = 120

STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/logo.svg": ("logo.svg", "image/svg+xml"),
}

SAFE_HEADERS = {
    "Content-Security-Policy":
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
        "manifest-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store",
}


def digest(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


class Denied(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Doors:
    """Who has a key. Only fingerprints of keys are stored, never the keys."""

    def __init__(self, store):
        self.store = store

    def ticket(self):
        """A one-time key for the start command, so the laptop's browser gets in."""
        ticket = secrets.token_urlsafe(32)
        self.store.run("DELETE FROM tickets WHERE expires < ?", (time.time(),))
        self.store.run("INSERT INTO tickets VALUES (?, ?)", (digest(ticket), time.time() + TICKET_SECONDS))
        return ticket

    def use_ticket(self, ticket):
        return self.store.run("DELETE FROM tickets WHERE ticket_hash = ? AND expires > ?",
                              (digest(ticket), time.time())) == 1

    def let_in(self, role, name):
        token = secrets.token_urlsafe(32)
        self.store.run("DELETE FROM devices WHERE expires < ?", (time.time(),))
        self.store.run("INSERT INTO devices VALUES (?, ?, ?, ?, ?)",
                       (digest(token), role, name, time.strftime("%Y-%m-%d"),
                        time.time() + SESSION_DAYS * 86400))
        return token

    def who(self, token):
        if not token:
            return None
        found = self.store.rows("SELECT * FROM devices WHERE token_hash = ? AND expires > ?",
                                (digest(token), time.time()))
        return found[0] if found else None


def page_token(token):
    """Proves a change came from our own page. Other sites cannot read it."""
    return hmac.new(token.encode(), b"bellproof page", hashlib.sha256).hexdigest()


def routes(app):
    """(method, path pattern, handler). A handler gets the request and any path parts."""
    return [
        ("GET", r"/api/me", lambda r: {"role": r.device["role"], "token": page_token(r.token)}),
        ("GET", r"/api/repos", lambda r: app.about_repos()),
        ("POST", r"/api/github", lambda r: app.set_github(r.body.get("name", ""))),
        ("POST", r"/api/repos", lambda r: app.choose(r.body.get("repos"))),
        ("GET", r"/api/job", lambda r: {"job": app.jobs.view()}),
        ("POST", r"/api/job/stop", lambda r: app.jobs.current and app.jobs.current.stop() or {}),
        ("GET", r"/api/drafts", lambda r: {"drafts": app.store.drafts()}),
        ("POST", r"/api/drafts", lambda r: app.new_draft(r.body.get("text", ""), r.body.get("repos"))),
        ("GET", r"/api/drafts/(\d+)", lambda r, n: app.draft_view(n)),
        ("POST", r"/api/drafts/(\d+)/edit",
         lambda r, n: app.edit(n, r.body.get("text", ""), r.body.get("seen"), r.body.get("repos"))),
        ("POST", r"/api/drafts/(\d+)/check", lambda r, n: app.check(n)),
        ("POST", r"/api/drafts/(\d+)/softer",
         lambda r, n: app.use_softer(n, r.body.get("start"), r.body.get("seen"))),
        ("POST", r"/api/drafts/(\d+)/confirm",
         lambda r, n: app.confirm(n, r.body.get("claim"), r.body.get("hash"))),
        ("POST", r"/api/drafts/(\d+)/approve",
         lambda r, n: app.approve(n, r.body.get("hash"), r.body.get("cautions_ok"))),
        ("POST", r"/api/drafts/(\d+)/reject", lambda r, n: app.reject(n)),
        ("POST", r"/api/drafts/(\d+)/posted", lambda r, n: app.mark_posted(n)),
        ("POST", r"/api/drafts/(\d+)/delete", lambda r, n: app.delete(n)),
        ("GET", r"/api/exam", lambda r: app.exam_list()),
        ("GET", r"/api/exam/(\w+)/places", lambda r, c: app.exam_places(c)),
        ("GET", r"/api/exam/(\w+)/search", lambda r, c: app.exam_search(c, r.query.get("q", ""))),
        ("GET", r"/api/exam/(\w+)/file", lambda r, c: app.exam_file(c, r.query.get("path", ""))),
        ("POST", r"/api/exam/(\w+)/answer",
         lambda r, c: app.exam_answer(c, r.body.get("answer"), r.body.get("evidence", ""))),
    ]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "Bellproof", ""
    timeout = 30  # a stuck visitor cannot hold a line open for ever
    token = device = None

    def log_message(self, *args):
        pass  # addresses can hold one-time keys, so nothing is logged

    # ---- answering ----

    def send(self, status, body=b"", kind="application/json; charset=utf-8", extra=()):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.send_response(status)
        for name, value in SAFE_HEADERS.items():
            self.send_header(name, value)
        for name, value in extra:
            self.send_header(name, value)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def cookie_header(self, token):
        return ("Set-Cookie", f"{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/; "
                              f"Max-Age={SESSION_DAYS * 86400}")

    # ---- the guards ----

    def guard_host(self):
        if self.headers.get("Host", "") not in self.server.hosts:
            raise Denied(421, "Wrong address.")

    def guard_change(self):
        """A change must come from our own page."""
        if self.headers.get("Origin") != f"http://{self.headers.get('Host')}":
            raise Denied(403, "This did not come from the Bellproof page.")
        if self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
            raise Denied(403, "This did not come from the Bellproof page.")

    def guard_session(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
        except CookieError:
            cookie = None
        self.token = cookie.value if cookie else ""
        self.device = self.server.doors.who(self.token)
        if not self.device:
            raise Denied(401, "This browser is not connected to Bellproof.")

    def guard_page_token(self):
        given = self.headers.get("X-Bellproof", "")
        if not hmac.compare_digest(given.encode(), page_token(self.token).encode()):
            raise Denied(403, "The page is out of date. Reload it.")

    def read_body(self):
        length = self.headers.get("Content-Length", "")
        if self.headers.get("Transfer-Encoding") or not length.isdigit():
            self.close_connection = True
            raise Denied(411, "Bad request.")
        if int(length) > MAX_BODY:
            self.close_connection = True
            raise Denied(413, "That is too big.")
        return self.rfile.read(int(length))

    def read_json(self):
        raw = self.read_body()
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            raise Denied(415, "Bad request.")
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            raise Denied(400, "Bad request.")
        if not isinstance(body, dict):
            raise Denied(400, "Bad request.")
        return body

    # ---- the way in ----

    def do_GET(self):
        self.answer("GET")

    do_HEAD = do_GET

    def do_POST(self):
        self.answer("POST")

    def answer(self, method):
        try:
            self.handle_request(method)
        except Denied as error:
            self.fail(error.status, error)
        except (Refused, Busy) as error:
            self.fail(409, error)
        except KeyError as error:
            self.fail(404, error.args[0] if error.args else "Not found.")
        except (ValueError, RuntimeError, TypeError) as error:
            self.fail(400, error)
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception:
            traceback.print_exc()
            self.fail(500, "Something broke in Bellproof. The black window on the laptop shows the details.")

    def fail(self, status, message):
        if self.command == "POST":
            self.close_connection = True  # part of the body may still be unread
        self.send(status, {"message": str(message)})

    def handle_request(self, method):
        self.guard_host()
        address = urlsplit(self.path)
        path = unquote(address.path)
        self.query = dict(parse_qsl(address.query))
        if method == "GET" and path in STATIC:
            name, kind = STATIC[path]
            return self.send(200, (WEB / name).read_bytes(), kind)
        if method == "GET" and path == "/open":
            if self.server.kind != "laptop" or not self.server.doors.use_ticket(self.query.get("t", "")):
                raise Denied(403, "This start link was already used. Start Bellproof again.")
            token = self.server.doors.let_in("laptop", "This laptop")
            return self.send(303, b"", extra=[("Location", "/"), self.cookie_header(token)])
        if method == "POST":
            self.guard_change()
        self.guard_session()
        if method == "POST":
            self.guard_page_token()
            self.body = self.read_json()
        for wanted, pattern, handler in self.server.routes:
            match = re.fullmatch(pattern, path)
            if match and wanted == method:
                return self.send(200, handler(self, *match.groups()))
        raise Denied(404, "Not found.")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows "reuse" would let a second program share our address and listen in.
    allow_reuse_address = sys.platform != "win32"
    kind = "laptop"

    def __init__(self, app, doors, address=("127.0.0.1", PORT)):
        self.doors, self.routes = doors, routes(app)
        super().__init__(address, Handler)
        port = self.server_address[1]
        self.url = f"http://{address[0]}:{port}"
        self.hosts = {f"{address[0]}:{port}"}

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            traceback.print_exc()
