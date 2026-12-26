import pytest

from bellproof import drafting, review
from bellproof.checker import Checker
from bellproof.store import Refused, Store

from .fakes import FakeBackend, verdict

REPO = "someone/toy"


def idea(title, quote="Add note saving with a limit", repo=REPO):
    return {"title": title, "angle": "a", "repo": repo, "quote": quote}


def test_only_ideas_that_rest_on_a_real_line(toy):
    fake = FakeBackend({"ideas": [idea("Made up", "we have a million users"), idea("Other repo", repo="x/y"),
                                  {"title": "no quote"}, "nonsense", idea("The limit on notes")]})
    assert [i["title"] for i in drafting.suggest({REPO: toy}, [], fake)] == ["The limit on notes"]


def test_old_topics_do_not_come_back(toy):
    fake = FakeBackend({"ideas": [idea("Why notes have a limit"), idea("Saving with SQLite"), idea("SQLite saving")]})
    found = drafting.suggest({REPO: toy}, ["Notes have a limit"], fake)
    assert [i["title"] for i in found] == ["Saving with SQLite"]
    assert "Notes have a limit" in fake.prompts[0]


def test_an_invented_number_gets_one_rewrite(index):
    fake = FakeBackend({"post": "It keeps 40 notes for 9,000 users."}, {"post": "It keeps 40 notes."})
    assert drafting.write("The limit on notes, MAX_NOTES", index, fake) == "It keeps 40 notes."
    assert "9000" in fake.prompts[1]


def test_numbers_in_a_blank_are_not_the_ais(index):
    assert drafting.invented_numbers("Fine. [your words: 3 things]", "x", []) == []


@pytest.mark.parametrize("text", ["We did it for Acme Corp.", "ACME-CORP rules", "#AcmeCorp", "acme  corp's app", "Ac\u200bme Corp"])
def test_private_words_are_caught(text):
    assert drafting.blocked_in(text, ["acme corp"]) == ["acme corp"]


def test_private_words_do_not_catch_everything():
    assert drafting.blocked_in("I separate things", ["rate"]) == []
    assert drafting.blocked_in("A stick", ["TI"]) == []
    assert drafting.blocked_in("The TI team", ["TI"]) == ["TI"]
    assert drafting.blocked_in("anything", ["", "--"]) == []


def test_a_blank_stops_the_post_and_is_never_sent_for_checking(index):
    fake = FakeBackend({"claims": ["It keeps at most 40 notes"]}, verdict("backed", "MAX_NOTES = 40"))
    check = review.check_text("It keeps at most 40 notes.\n[your words: why]", Checker(index, fake, [REPO]))
    assert [s["light"] for s in check["sentences"]] == ["go", "stop"]
    assert not any("your words" in p for p in fake.prompts)


def test_a_draft_is_checked_at_once_and_labelled(app):
    app.write_draft("Notes in SQLite", [REPO])
    app.jobs.wait()
    number = app.jobs.view()["ref"]
    draft = app.draft_view(number)
    kinds = [s["claims"][0]["verdict"] for s in draft["sentences"]]
    assert draft["ai"] and draft["checked"]
    assert "blank" in kinds and "ai_opinion" in kinds
    with pytest.raises(Refused):
        app.approve(number, draft["hash"], True)
    # Once you rewrite the opinion, it is yours.
    mine = "My tiny tool stores notes in SQLite. I really love small tools."
    app.edit(number, mine, draft["text"])
    app.check(number)
    app.jobs.wait()
    assert [s["claims"][0]["verdict"] for s in app.draft_view(number)["sentences"]] == ["backed", "opinion"]


def test_ideas_are_kept_and_not_shown_twice(app):
    app.suggest([REPO])
    app.jobs.wait()
    assert len(app.ideas_view()["ideas"]) == 3
    app.suggest([REPO])
    app.jobs.wait()
    assert "No new idea" in app.jobs.view()["message"]


def test_a_private_word_stops_everything(app):
    draft = app.new_draft("It stores notes in SQLite.", [REPO])
    app.check(draft["id"])
    app.jobs.wait()
    app.set_blocked_words("SQLite\n\nAcme Corp")
    assert app.blocked_words() == ["SQLite", "Acme Corp"]
    with pytest.raises(Refused):  # also when the word was added after the check
        app.approve(draft["id"], draft["hash"])
    with pytest.raises(ValueError):
        app.write_draft("A post about Acme Corp", [REPO])
    app.check(draft["id"])
    app.jobs.wait()
    assert "private word" in app.jobs.view()["message"]


def test_an_older_file_gets_the_new_column(tmp_path):
    import sqlite3
    from bellproof import store
    old = sqlite3.connect(tmp_path / "app.db")
    old.executescript(store.TABLES)
    old.close()
    made = Store(tmp_path / "app.db")
    assert made.draft(made.add_draft("x", []))["ai_text"] == ""
    made.close()
