import re
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

import bellproof
from bellproof.linkedin import NotPosted, Unsure, escape, post_url
from bellproof.store import Refused
from bellproof.vault import WindowsVault

from .browser import Browser

TEXT = "It stores notes in SQLite. I enjoyed this (a lot)."
BACK = "http://localhost:8750/linkedin/callback"


def sign_in(linkedin, **changes):
    state = parse_qs(urlsplit(linkedin.start_sign_in(BACK)).query)["state"][0]
    linkedin.finish_sign_in({"code": "a-code", "state": state} | changes)


@pytest.fixture
def ready(app, fake):
    """An approved post and a connected pretend LinkedIn."""
    app.linkedin.save_keys("client-id-1", "client-secret-1")
    sign_in(app.linkedin)
    draft = app.new_draft(TEXT, ["someone/toy"])
    app.check(draft["id"])
    app.jobs.wait()
    draft = app.draft_view(draft["id"])
    return app.approve(draft["id"], draft["hash"])


def test_escaping_follows_little_text_format():
    assert escape(r"a (b) [c] {d} <e> f_g h*i ~j @k l|m \n") == \
        r"a \(b\) \[c\] \{d\} \<e\> f\_g h\*i \~j \@k l\|m \\n"
    assert escape("I like #python and C#, issue#4 # x") == r"I like #python and C\#, issue\#4 \# x"
    assert escape("plain text, 100% \"fine\".\n\nBye") == "plain text, 100% \"fine\".\n\nBye"


def test_signing_in(fake, app):
    linkedin = app.linkedin
    linkedin.save_keys("client-id-1", "client-secret-1")
    sign_in(linkedin)
    assert fake.form == {"grant_type": "authorization_code", "code": "a-code", "client_id": "client-id-1",
                         "client_secret": "client-secret-1", "redirect_uri": BACK}
    view = linkedin.view()
    assert (view["connected"], view["name"]) == (True, "Test Person") and view["days"] in (59, 60)
    assert "a-token" not in str(view) and "client-secret-1" not in str(view)


def test_answers_nobody_asked_for_are_refused(app):
    linkedin = app.linkedin
    linkedin.save_keys("client-id-1", "client-secret-1")
    with pytest.raises(ValueError):
        linkedin.finish_sign_in({"code": "x", "state": ""})
    with pytest.raises(ValueError):
        sign_in(linkedin, state="guess")
    sign_in(linkedin)
    with pytest.raises(ValueError):  # the same answer again
        linkedin.finish_sign_in({"code": "a-code", "state": "guess"})


def test_cancelling_is_said_plainly(app):
    app.linkedin.save_keys("client-id-1", "client-secret-1")
    sign_in(app.linkedin, error="user_cancelled_login")
    assert "cancelled" in app.linkedin.view()["note"]
    assert not app.linkedin.view()["connected"]


def test_an_approved_post_goes_out_once(app, fake, ready):
    done = app.post(ready["id"], ready["hash"], "CONNECTIONS")
    assert (done["state"], done["post_url"]) == ("posted", "https://www.linkedin.com/feed/update/urn:li:share:123/")
    headers, body = fake.posts[0]
    assert headers["Linkedin-Version"] == "202611" and headers["Authorization"] == "Bearer a-token"
    assert body["author"] == "urn:li:person:abc123" and body["visibility"] == "CONNECTIONS"
    assert body["commentary"] == r"It stores notes in SQLite. I enjoyed this \(a lot\)."
    for again in ("PUBLIC", "CONNECTIONS"):
        with pytest.raises(Refused):
            app.post(ready["id"], ready["hash"], again)
    assert len(fake.posts) == 1


def test_the_same_words_cannot_go_out_twice(app, fake, ready):
    app.post(ready["id"], ready["hash"], "PUBLIC")
    twin = app.new_draft(TEXT, ["someone/toy"])
    app.check(twin["id"])
    app.jobs.wait()
    app.approve(twin["id"], twin["hash"])
    with pytest.raises(Refused):
        app.post(twin["id"], twin["hash"], "PUBLIC")
    assert len(fake.posts) == 1


def test_only_approved_and_unchanged_words(app, fake, ready):
    with pytest.raises(Refused):
        app.post(ready["id"], "0" * 64, "PUBLIC")
    app.edit(ready["id"], TEXT + " More.", TEXT)
    with pytest.raises(Refused):
        app.post(ready["id"], ready["hash"], "PUBLIC")
    assert fake.posts == []


def test_a_private_word_added_later_still_stops_it(app, fake, ready):
    app.set_blocked_words("SQLite")
    with pytest.raises(Refused):
        app.post(ready["id"], ready["hash"], "PUBLIC")
    assert fake.posts == []


def test_two_clicks_at_once_make_one_post(app, fake, ready):
    results = []

    def click():
        try:
            results.append(app.post(ready["id"], ready["hash"], "PUBLIC")["state"])
        except Refused:
            results.append("refused")

    clicks = [threading.Thread(target=click) for _ in range(5)]
    [c.start() for c in clicks]
    [c.join() for c in clicks]
    assert sorted(results) == ["posted"] + ["refused"] * 4
    assert len(fake.posts) == 1


@pytest.mark.parametrize("answer", [400, 401, 403, 422, 429])
def test_a_clear_no_keeps_the_yes_and_does_not_retry(app, fake, ready, answer):
    fake.answer = answer
    with pytest.raises(ValueError, match="Nothing was posted"):
        app.post(ready["id"], ready["hash"], "PUBLIC")
    assert app.draft_view(ready["id"])["state"] == "approved"
    assert len(fake.posts) == 1


@pytest.mark.parametrize("answer", ["slow", "hang up", 500, 503, 302])
def test_no_clear_answer_waits_for_you(app, fake, ready, answer):
    fake.answer = answer
    assert app.post(ready["id"], ready["hash"], "PUBLIC")["state"] == "unsure"
    with pytest.raises(Refused):
        app.post(ready["id"], ready["hash"], "PUBLIC")
    with pytest.raises(Refused):
        app.edit(ready["id"], "x", TEXT)
    with pytest.raises(Refused):
        app.delete(ready["id"])
    assert len(fake.posts) == 1 and fake.strays == []  # the key never followed the redirect
    assert app.settle(ready["id"], False)["state"] == "approved"


def test_saying_it_is_there(app, fake, ready):
    fake.answer = 500
    app.post(ready["id"], ready["hash"], "PUBLIC")
    assert app.settle(ready["id"], True)["state"] == "posted"


def test_a_crash_while_posting_is_not_forgotten(app, ready):
    app.store.start_posting(ready["id"], ready["hash"])
    app.store.after_a_crash()
    assert app.draft_view(ready["id"])["state"] == "unsure"


def test_an_old_sign_in_posts_nothing(app, fake, ready):
    app.linkedin.vault.kept["token"]["ends"] = time.time() - 1
    with pytest.raises(ValueError):
        app.post(ready["id"], ready["hash"], "PUBLIC")
    assert fake.posts == []


def test_not_reaching_linkedin_is_a_clear_no(app):
    linkedin = app.linkedin
    linkedin.save_keys("client-id-1", "client-secret-1")
    sign_in(linkedin)
    linkedin.api = "http://127.0.0.1:9"
    with pytest.raises((NotPosted, Unsure)):
        linkedin.post("x")


def test_only_the_app_can_reach_posting():
    """The files that talk to the AI know nothing about LinkedIn."""
    folder = Path(bellproof.__file__).parent
    for name in ("backends", "checker", "claims", "drafting", "evidence", "facts", "review", "jobs"):
        code = (folder / f"{name}.py").read_text(encoding="utf-8")
        assert not re.search(r"import.*(linkedin|vault|app)\b|/rest/posts", code), name
    callers = [f.name for f in folder.glob("*.py") if "linkedin.post(" in f.read_text(encoding="utf-8")]
    assert callers == ["app.py"]


def test_links_to_posts_are_made_only_from_real_ids():
    assert post_url("urn:li:ugcPost:5").endswith("urn:li:ugcPost:5/")
    assert post_url("javascript:alert(1)") == "" and post_url(None) == ""


def test_the_browser_way_round(server, laptop):
    """Keys, sign-in at the pretend LinkedIn, and the way back."""
    assert laptop.ask("POST", "/api/linkedin/keys", {"id": "client-id-1", "secret": "client-secret-1"})[1]["keys"]
    url = laptop.ask("POST", "/api/linkedin/connect", {})[1]["url"]
    asked = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    port = server.server_address[1]
    assert asked["redirect_uri"] == f"http://localhost:{port}/linkedin/callback"
    assert asked["scope"] == "openid profile w_member_social"
    way_back = Browser(server)  # LinkedIn's redirect brings no cookie
    host = f"localhost:{port}"
    assert way_back.ask("GET", "/linkedin/callback?code=x&state=guess", Host=host)[0] == 400
    assert way_back.ask("GET", f"/linkedin/callback?code=x&state={asked['state']}", Host=host)[0] == 303
    assert way_back.headers["Location"] == f"http://127.0.0.1:{port}/#/linkedin"
    assert way_back.ask("GET", "/api/linkedin", Host=host)[0] == 421  # that name opens nothing else
    assert laptop.ask("GET", "/api/linkedin")[1]["connected"]


def test_a_phone_cannot_touch_the_keys(server, laptop):
    laptop.ask("POST", "/api/phone/on", {"address": "127.0.0.2"})
    phone = Browser(server.phone._server)
    phone.ask("POST", "/api/pair", {"code": server.phone.view()["code"]})
    phone.token = phone.ask("GET", "/api/me")[1]["token"]
    for path in ("keys", "connect", "forget"):
        assert phone.ask("POST", f"/api/linkedin/{path}", {})[0] == 403
    assert phone.ask("GET", "/linkedin/callback?state=x")[0] in (401, 404)
    assert phone.ask("GET", "/api/linkedin")[0] == 200


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_windows_credential_manager():
    vault = WindowsVault("Bellproof-test/")
    try:
        assert vault.read("x") is None
        vault.write("x", {"token": "pretend é " + "a" * 1200})
        assert vault.read("x")["token"].startswith("pretend é")
    finally:
        vault.delete("x")
    assert vault.read("x") is None
    vault.delete("x")  # deleting twice is fine
