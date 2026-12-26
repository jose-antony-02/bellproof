from .browser import Browser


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


def test_the_font_comes_from_the_app_and_nothing_from_the_internet(laptop):
    assert laptop.ask("GET", "/roboto-flex.woff")[0] == 200
    assert laptop.headers["Content-Type"] == "font/woff"
    rules = laptop.headers["Content-Security-Policy"]
    assert "font-src 'self';" in rules and "http" not in rules and "unsafe" not in rules
    from bellproof.server import WEB
    assert "OPEN FONT LICENSE" in (WEB / "roboto-flex-OFL.txt").read_text(encoding="utf-8")
    for name in ("app.css", "index.html"):
        text = (WEB / name).read_text(encoding="utf-8")
        assert "//" not in text and "@import" not in text and " style=" not in text
