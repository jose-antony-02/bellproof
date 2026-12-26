import io
import zipfile

import pytest

from bellproof import profile
from bellproof.store import Refused

REPO = "someone/toy"
PROFILE = ("First Name,Last Name,Address,Birth Date,Headline,Summary,Websites\n"
           'Test,Person,1 Secret Street,Jan 1,"Data analyst","I like data. Mail me: test@example.com or +49 170 1234567.",x\n')
POSITIONS = "Company Name,Title,Description,Location,Started On,Finished On\nAcme,Analyst,I made reports.,Here,Jan 2024,\n"
SKILLS = "\ufeffName\nPython\nSQLite\nKubernetes\nPython\n"


def make_zip(**extra):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, text in {"Profile.csv": PROFILE, "Positions.csv": POSITIONS, "Skills.csv": SKILLS,
                           "messages.csv": "FROM,CONTENT\nfriend,private message\n",
                           "Connections.csv": "Name\nsomeone else\n", **extra}.items():
            archive.writestr(name, text)
    return out.getvalue()


def make_pdf(lines):
    """The smallest PDF with some text in it."""
    text = b"BT /F1 12 Tf 14 TL 50 800 Td " + b" ".join(b"(%s) Tj T*" % l.encode() for l in lines) + b" ET"
    parts = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
             b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 850]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
             b"<</Length %d>>stream\n%s\nendstream" % (len(text), text),
             b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    raw, places = b"%PDF-1.4\n", []
    for i, part in enumerate(parts, 1):
        places.append(len(raw))
        raw += b"%d 0 obj%s\nendobj\n" % (i, part)
    table = b"".join(b"%010d 00000 n \n" % p for p in places)
    return raw + b"xref\n0 6\n0000000000 65535 f \n" + table + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(raw)


def test_only_profile_files_and_columns_are_read(monkeypatch):
    opened = []
    real = zipfile.ZipFile.read
    monkeypatch.setattr(zipfile.ZipFile, "read", lambda self, item, *a: opened.append(item.filename) or real(self, item, *a))
    found = profile.read_file("Basic_LinkedInDataExport.zip", make_zip())
    assert sorted(opened) == ["Positions.csv", "Profile.csv", "Skills.csv"]
    assert found["headline"] == "Data analyst"
    assert found["skills"] == ["Python", "SQLite", "Kubernetes"]
    assert found["positions"][0]["company"] == "Acme"
    for private in ("private message", "Secret Street", "Jan 1", "test@example.com", "1234567", "someone else"):
        assert private not in str(found)


def test_single_files_and_wrong_files():
    assert profile.read_file("Skills.csv", SKILLS.encode())["skills"]
    for name, raw in (("messages.csv", b"FROM\nx"), ("x.zip", b"PK\x03\x04broken"), ("photo.png", b"\x89PNG"), ("Skills.csv", b"Name\n")):
        with pytest.raises(ValueError):
            profile.read_file(name, raw)


def test_years_and_small_numbers_survive_the_scrub():
    assert profile.scrub("From 2019 - 2024 I made 1,200 reports") == "From 2019 - 2024 I made 1,200 reports"


def test_a_pdf_works_with_the_helper():
    pytest.importorskip("pypdf")
    found = profile.read_file("Profile.pdf", make_pdf([
        "Contact", "someone@example.com", "Top Skills", "Python", "SQL", "Summary", "I like data.", "Experience",
        "Acme", "Analyst", "Page 1 of 1", "Education", "A school"]))
    assert found["about"] == "I like data."
    assert found["skills"] == ["Python", "SQL"]
    assert "Analyst" in found["positions"][0]["text"] and "school" not in str(found) and "example.com" not in str(found)


def test_a_pdf_without_the_helper_says_what_to_do(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "pypdf", None)
    with pytest.raises(profile.NeedsHelper, match="pip install pypdf"):
        profile.read_file("Profile.pdf", b"%PDF-1.4")


def test_skills_need_a_place_in_the_code(index):
    report = profile.skills_report(["SQL", "Kubernetes", "SQLite3"], index)
    seen = {r["skill"]: r["ref"] for r in report["rows"]}
    assert seen["Kubernetes"] == "" and seen["SQL"] == ""
    assert seen["SQLite3"].startswith("app.py")
    assert report["extra"] == ["Python"]


def test_from_file_to_a_checked_section(app):
    app.add_profile_file("x.zip", make_zip())
    app.improve_profile([REPO])
    app.jobs.wait()
    view = app.profile_view()
    assert [b["id"] for b in view["better"]] == ["headline", "about", "job1"]  # job9 was made up
    assert view["better"][2]["numbers"] == ["12"]
    draft = app.check_section("about", "better")
    app.jobs.wait()
    draft = app.draft_view(draft["id"])
    assert (draft["kind"], draft["light"]) == ("profile", "stop")  # the gap is still open
    now = app.check_section("about", "now")
    app.jobs.wait()
    assert app.draft_view(now["id"])["title"] == "About (as it is now)"
    assert app.store.drafts() == []  # profile texts are not in the list of posts
    app.keep_skill("Kubernetes", True)
    assert app.profile_view()["kept"] == ["Kubernetes"]


def test_a_profile_text_can_never_be_posted(app, fake):
    app.linkedin.vault.write("token", {"token": "t", "person": "p", "name": "", "ends": 9e12})
    number = app.store.add_draft("It stores notes in SQLite.", [REPO], kind="profile")
    app.check(number)
    app.jobs.wait()
    draft = app.approve(number, app.draft_view(number)["hash"])
    with pytest.raises(Refused):
        app.post(number, draft["hash"], "PUBLIC")
    assert fake.posts == []


def test_forgetting_deletes_it(app):
    app.add_profile_file("x.zip", make_zip())
    app.store.add_draft("x", [], kind="profile")
    view = app.forget_profile()
    assert view["profile"] is None and app.store.drafts("profile") == []


def test_private_words_keep_the_profile_away_from_the_ai(app):
    app.add_profile_file("x.zip", make_zip())
    app.set_blocked_words("Acme")
    with pytest.raises(ValueError, match="Acme"):
        app.improve_profile([REPO])


def test_the_file_arrives_through_the_page(server, laptop):
    import http.client
    line = http.client.HTTPConnection(laptop.address, laptop.port, timeout=5)
    headers = {"Host": laptop.host, "Cookie": laptop.cookie, "Origin": f"http://{laptop.host}", "X-Bellproof": laptop.token,
               "Content-Type": "application/octet-stream"}
    line.request("POST", "/api/profile/file?name=x.zip", make_zip(), headers)
    assert line.getresponse().status == 200
    line.close()
    laptop.ask("POST", "/api/phone/on", {"address": "127.0.0.2"})
    from .browser import Browser
    phone = Browser(server.phone._server)
    phone.ask("POST", "/api/pair", {"code": server.phone.view()["code"]})
    phone.token = phone.ask("GET", "/api/me")[1]["token"]
    assert phone.ask("POST", "/api/profile/file?name=x.zip", {})[0] == 403
    assert phone.ask("GET", "/api/profile")[1]["profile"]["headline"] == "Data analyst"


def test_sqlite3_in_the_code_shows_sqlite(index):
    assert profile.skills_report(["SQLite"], index)["rows"][0]["ref"].startswith("app.py")
    assert "SQLite" in profile.skills_report([], index)["extra"]
