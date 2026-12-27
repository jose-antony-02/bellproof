"""The small web server behind the page. Standard library only.

Who may talk to it:
- It listens on this computer only (127.0.0.1). Your phone gets a second door (phone.py)
  only while you keep that switched on.
- Every request needs a session cookie. The laptop gets one from the start command,
  a phone gets one by typing a one-time code.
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
from socketserver import TCPServer
from urllib.parse import parse_qsl, unquote, urlsplit

from .jobs import Busy
from .linkedin import CALLBACK
from .phone import PhoneDoor, is_private
from .store import Refused

PORT = 8750
WEB = Path(__file__).parent / "web"
COOKIE = "bellproof"
MAX_BODY = 200_000
SESSION_DAYS = {"laptop": 90, "phone": 30}
TICKET_SECONDS = 120

STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/desk.js": ("desk.js", "text/javascript; charset=utf-8"),
    "/logo.svg": ("logo.svg", "image/svg+xml"),
    "/app.webmanifest": ("app.webmanifest", "application/manifest+json"),
    "/icon-180.png": ("icon-180.png", "image/png"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
    "/roboto-flex.woff": ("roboto-flex.woff", "font/woff"),
}

SAFE_HEADERS = {
    "Content-Security-Policy":
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; font-src 'self'; "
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
                        time.time() + SESSION_DAYS[role] * 86400))
        return token

    def who(self, token, role):
        """A phone's key does not open the laptop's door, or the other way round."""
        if not token:
            return None
        found = self.store.rows("SELECT * FROM devices WHERE token_hash = ? AND role = ? AND expires > ?",
                                (digest(token), role, time.time()))
        return found[0] if found else None

    def phones(self):
        return self.store.rows("SELECT rowid AS id, name, added FROM devices "
                               "WHERE role = 'phone' AND expires > ? ORDER BY rowid", (time.time(),))

    def forget(self, number):
        self.store.run("DELETE FROM devices WHERE role = 'phone' AND rowid = ?", (number,))


def page_token(token):
    """Proves a change came from our own page. Other sites cannot read it."""
    return hmac.new(token.encode(), b"bellproof page", hashlib.sha256).hexdigest()


LAPTOP_ONLY = ("/api/phone", "/api/linkedin/", "/api/profile/file", "/api/upwork/")
MAX_FILE = 100_000_000  # a profile download; only a few small files in it are opened


def phone_routes(phone, doors):
    def then(*work):
        return phone.view()

    return [
        ("GET", r"/api/phone", lambda r: phone.view()),
        ("POST", r"/api/phone/on", lambda r: then(phone.on(str(r.body.get("address", ""))))),
        ("POST", r"/api/phone/off", lambda r: then(phone.off())),
        ("POST", r"/api/phone/code", lambda r: then(phone.new_code())),
        ("POST", r"/api/phone/forget", lambda r: then(doors.forget(r.body.get("id")))),
    ]


def linkedin_routes(app, redirect):
    def view():
        return {**app.linkedin.view(), "redirect": redirect}

    def then(*work):
        return view()

    return [
        ("GET", r"/api/linkedin", lambda r: view()),
        ("POST", r"/api/linkedin/keys",
         lambda r: then(app.linkedin.save_keys(r.body.get("id", ""), r.body.get("secret", "")))),
        ("POST", r"/api/linkedin/connect", lambda r: {"url": app.linkedin.start_sign_in(redirect)}),
        ("POST", r"/api/linkedin/forget", lambda r: then(app.linkedin.forget())),
        ("POST", r"/api/drafts/(\d+)/post",
         lambda r, n: app.post(n, r.body.get("hash"), r.body.get("visible_to"))),
        ("POST", r"/api/drafts/(\d+)/settle", lambda r, n: app.settle(n, r.body.get("is_there"))),
    ]


def desk_routes(desk):
    return [
        ("GET", r"/api/home", lambda r: desk.home()),
        ("POST", r"/api/ask", lambda r: desk.ask(r.body.get("message", ""))),
        ("POST", r"/api/ask/forget", lambda r: desk.forget_ask()),
        ("POST", r"/api/drafts/(\d+)/numbers", lambda r, n: desk.set_numbers(n, r.body)),
        ("GET", r"/api/jobs", lambda r: desk.view()),
        ("POST", r"/api/jobs", lambda r: desk.add(r.body.get("text", ""), r.body.get("url", ""), r.body.get("taken", ""))),
        ("POST", r"/api/jobs/find", lambda r: desk.find(r.body.get("words", []))),
        ("POST", r"/api/jobs/rules", lambda r: desk.set_rules(r.body)),
        ("POST", r"/api/jobs/facts", lambda r: desk.set_facts(r.body.get("facts", ""))),
        ("POST", r"/api/jobs/hide", lambda r: desk.hide(r.body.get("url", ""))),
        ("GET", r"/api/jobs/(\d+)", lambda r, n: desk.gig_view(n)),
        ("POST", r"/api/jobs/(\d+)/compare", lambda r, n: desk.compare(n, r.body.get("repos"))),
        ("POST", r"/api/jobs/(\d+)/write", lambda r, n: desk.write(n, r.body.get("message", ""))),
        ("POST", r"/api/jobs/(\d+)/move", lambda r, n: desk.move(n, r.body.get("state"))),
        ("POST", r"/api/jobs/(\d+)/delete", lambda r, n: desk.delete(n)),
        ("POST", r"/api/upwork/check", lambda r: desk.upwork_check()),
        ("POST", r"/api/upwork/off", lambda r: desk.upwork_off()),
    ]


def routes(app):
    """(method, path pattern, handler). A handler gets the request and any path parts."""
    return [
        ("GET", r"/api/me", lambda r: {"role": r.device["role"], "token": page_token(r.token)}),
        ("GET", r"/api/repos", lambda r: app.about_repos()),
        ("POST", r"/api/github", lambda r: app.set_github(r.body.get("name", ""))),
        ("POST", r"/api/repos", lambda r: app.choose(r.body.get("repos"))),
        ("GET", r"/api/job", lambda r: {"job": app.jobs.view()}),
        ("POST", r"/api/job/stop", lambda r: app.jobs.current and app.jobs.current.stop() or {}),
        ("GET", r"/api/ideas", lambda r: app.ideas_view()),
        ("POST", r"/api/ideas", lambda r: app.suggest(r.body.get("repos"))),
        ("POST", r"/api/write", lambda r: app.write_draft(r.body.get("idea", ""), r.body.get("repos"), r.body.get("title", ""))),
        ("POST", r"/api/private-words", lambda r: app.set_blocked_words(r.body.get("words", ""))),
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
        ("GET", r"/api/profile", lambda r: app.profile_view()),
        ("POST", r"/api/profile/file", lambda r: app.add_profile_file(r.query.get("name", ""), r.body)),
        ("POST", r"/api/profile/better", lambda r: app.improve_profile(r.body.get("repos"))),
        ("POST", r"/api/profile/check", lambda r: app.check_section(r.body.get("section"), r.body.get("which"))),
        ("POST", r"/api/profile/skill", lambda r: app.keep_skill(r.body.get("skill"), r.body.get("keep"))),
        ("POST", r"/api/profile/forget", lambda r: app.forget_profile()),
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
                              f"Max-Age={SESSION_DAYS[self.server.kind] * 86400}")

    # ---- the guards ----

    def guard_host(self):
        if self.server.closed:
            self.close_connection = True
            raise Denied(503, "Phone use is switched off on the laptop.")
        if not is_private(self.client_address[0]):
            raise Denied(403, "Bellproof does not answer the open internet.")
        back = self.command == "GET" and urlsplit(self.path).path == CALLBACK and self.server.kind == "laptop"
        if self.headers.get("Host", "") not in self.server.hosts and not (
                back and self.headers.get("Host") == urlsplit(self.server.redirect).netloc):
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
        self.device = self.server.doors.who(self.token, self.server.kind)
        if not self.device:
            raise Denied(401, "This browser is not connected to Bellproof.")

    def guard_page_token(self):
        given = self.headers.get("X-Bellproof", "")
        if not hmac.compare_digest(given.encode(), page_token(self.token).encode()):
            raise Denied(403, "The page is out of date. Reload it.")

    def read_body(self, most=MAX_BODY):
        length = self.headers.get("Content-Length", "")
        if self.headers.get("Transfer-Encoding") or not length.isdigit():
            raise Denied(411, "Bad request.")
        if int(length) > most:
            raise Denied(413, "That is too big.")
        self.body_read = True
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
        self.body_read = False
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
        if self.command == "POST" and not self.body_read:
            # Hanging up on a half-sent body would lose our answer, so read a bit more first.
            self.close_connection = True
            length = self.headers.get("Content-Length", "")
            left = min(int(length), 5 * MAX_BODY) if length.isdigit() else 0
            while left > 0 and (part := self.rfile.read(min(left, 65536))):
                left -= len(part)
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
        if method == "GET" and path == CALLBACK and self.server.kind == "laptop":
            # No cookie comes along from linkedin.com, so the one-time state is the key here.
            self.server.app.linkedin.finish_sign_in(self.query)
            return self.send(303, b"", extra=[("Location", f"{self.server.url}/#/linkedin")])
        if method == "POST":
            self.guard_change()
        if method == "POST" and path == "/api/pair" and self.server.kind == "phone":
            body = self.read_json()
            token = self.server.phone.pair(body.get("code", ""), body.get("name", ""))
            return self.send(200, {}, extra=[self.cookie_header(token)])
        self.guard_session()
        if self.server.kind != "laptop" and path.startswith(LAPTOP_ONLY):
            raise Denied(403, "Do this on the laptop.")
        if method == "POST":
            self.guard_page_token()
            self.body = self.read_body(MAX_FILE) if path == "/api/profile/file" else self.read_json()
        for wanted, pattern, handler in self.server.routes:
            match = re.fullmatch(pattern, path)
            if match and wanted == method:
                return self.send(200, handler(self, *match.groups()))
        raise Denied(404, "Not found.")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64  # the page asks for several files at once; with the usual 5, some were refused
    # On Windows "reuse" would let a second program share our address and listen in.
    allow_reuse_address = sys.platform != "win32"
    closed = False

    def __init__(self, app, doors, address=("127.0.0.1", PORT), phone=None):
        """The laptop's door makes the phone's door; `phone` is only given to that second one."""
        self.app, self.doors, self.kind = app, doors, "phone" if phone else "laptop"
        self.phone = phone or PhoneDoor(doors, self.open_for_phone)
        super().__init__(address, Handler)
        port = self.server_address[1]
        self.url = f"http://{address[0]}:{port}"
        self.hosts = {f"{address[0]}:{port}"}
        self.redirect = f"http://localhost:{port}{CALLBACK}"
        self.routes = routes(app) + desk_routes(app.desk) + phone_routes(self.phone, doors) + linkedin_routes(app, self.redirect)

    def open_for_phone(self, address):
        return Server(self.app, self.doors, (address, self.server_address[1]), phone=self.phone)

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        TCPServer.server_bind(self)  # skips a name lookup that can take seconds
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            traceback.print_exc()
