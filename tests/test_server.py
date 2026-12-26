import http.client
import json
import threading

import pytest

from bellproof.server import Doors, Server

from .demo import make_app


class Browser:
    """A tiny browser that keeps its cookie."""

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


@pytest.fixture
def server(tmp_path):
    app = make_app(tmp_path, delay=0)
    made = Server(app, Doors(app.store), ("127.0.0.1", 0))
    threading.Thread(target=made.serve_forever, daemon=True).start()
    made.app = app
    yield made
    made.shutdown()
    made.server_close()
    app.close()


@pytest.fixture
def laptop(server):
    browser = Browser(server)
    assert browser.open(server.doors.ticket()) == 303
    return browser


def test_without_a_key_nothing_is_visible(server):
    stranger = Browser(server)
    for path in ("/api/me", "/api/drafts", "/api/repos", "/api/exam", "/api/job", "/api/nothing"):
        assert stranger.ask("GET", path)[0] == 401
    assert stranger.ask("POST", "/api/drafts", {"text": "x"})[0] == 401
    assert stranger.open("wrong") == 403


def test_a_start_link_works_once(server):
    ticket = server.doors.ticket()
    assert Browser(server).open(ticket) == 303
    assert Browser(server).open(ticket) == 403


def test_the_cookie_is_locked_down(server, laptop):
    laptop.ask("GET", f"/open?t={server.doors.ticket()}")
    cookie = laptop.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    stored = str(server.app.store.rows("SELECT * FROM devices"))
    assert laptop.cookie.split("=")[1] not in stored


def test_other_sites_cannot_reach_in(laptop):
    new = {"text": "Hello there.", "repos": ["someone/toy"]}
    assert laptop.ask("GET", "/api/me", Host="evil.example:80")[0] == 421
    assert laptop.ask("GET", "/", Host="evil.example")[0] == 421
    assert laptop.ask("POST", "/api/drafts", new, Origin="http://evil.example")[0] == 403
    assert laptop.ask("POST", "/api/drafts", new, Origin=None)[0] == 403
    assert laptop.ask("POST", "/api/drafts", new, Sec_Fetch_Site="cross-site")[0] == 403
    assert laptop.ask("POST", "/api/drafts", new, X_Bellproof="wrong")[0] == 403
    assert laptop.ask("POST", "/api/drafts", new, Content_Type="text/plain")[0] == 415
    assert laptop.ask("POST", "/api/drafts", new)[0] == 200


def test_big_bodies_and_wrong_paths(laptop):
    assert laptop.ask("POST", "/api/drafts", {"text": "x" * 300_000})[0] == 413
    for path in ("/../bellproof/server.py", "/app.db", "/api/drafts/999", "/%2e%2e/data/app.db"):
        assert laptop.ask("GET", path)[0] == 404


def test_pages_carry_the_safety_headers(laptop):
    for path in ("/", "/app.js", "/app.css", "/logo.svg"):
        assert laptop.ask("GET", path)[0] == 200
        assert "default-src 'none'" in laptop.headers["Content-Security-Policy"]
        assert laptop.headers["Cache-Control"] == "no-store"


def test_a_whole_visit(server, laptop):
    status, draft = laptop.ask("POST", "/api/drafts", {"text": "It stores notes in SQLite.", "repos": ["someone/toy"]})
    assert laptop.ask("POST", f"/api/drafts/{draft['id']}/check", {})[0] == 200
    server.app.jobs.wait()
    draft = laptop.ask("GET", f"/api/drafts/{draft['id']}")[1]
    assert draft["light"] == "go"
    status, draft = laptop.ask("POST", f"/api/drafts/{draft['id']}/approve", {"hash": draft["hash"]})
    assert (status, draft["state"]) == (200, "approved")


def test_the_page_never_builds_html_from_text():
    from bellproof.server import WEB
    script = (WEB / "app.js").read_text(encoding="utf-8")
    for risky in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert risky not in script
    assert "proven" not in script.lower()
