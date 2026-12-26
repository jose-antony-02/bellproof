import pytest

from bellproof.backends import NotSignedIn
from bellproof.jobs import Busy, Jobs
from bellproof.store import Refused

from .demo import make_app

GOOD = "It stores notes in SQLite. I enjoyed this."


def checked(app, text):
    draft = app.new_draft(text, ["someone/toy"])
    app.check(draft["id"])
    app.jobs.wait()
    return app.draft_view(draft["id"])


def test_a_good_post_can_be_approved_and_marked_posted(app):
    draft = checked(app, GOOD)
    assert (draft["light"], draft["stops"]) == ("go", [])
    assert app.approve(draft["id"], draft["hash"])["state"] == "approved"
    assert app.mark_posted(draft["id"])["state"] == "posted"
    with pytest.raises(Refused):
        app.edit(draft["id"], "new", GOOD)


def test_nothing_unchecked_or_red_can_be_approved(app):
    draft = app.new_draft(GOOD, ["someone/toy"])
    with pytest.raises(Refused):
        app.approve(draft["id"], draft["hash"])
    red = checked(app, "It has 2,000 daily users.")
    assert red["light"] == "stop"
    with pytest.raises(Refused):
        app.approve(red["id"], red["hash"], True)


def test_any_edit_takes_the_yes_away(app):
    draft = checked(app, GOOD)
    app.approve(draft["id"], draft["hash"])
    after = app.edit(draft["id"], GOOD + "!", GOOD)
    assert (after["state"], after["checked"]) == ("held", False)
    with pytest.raises(Refused):
        app.approve(draft["id"], draft["hash"])
    with pytest.raises(Refused):
        app.mark_posted(draft["id"])
    # Typing the old words back does not bring the old yes back either.
    assert app.edit(draft["id"], GOOD, GOOD + "!")["state"] == "held"


def test_an_old_screen_cannot_overwrite_a_newer_text(app):
    draft = app.new_draft(GOOD, ["someone/toy"])
    app.edit(draft["id"], "Newer words.", GOOD)
    with pytest.raises(Refused):
        app.edit(draft["id"], "From an old screen.", GOOD)


def test_amber_needs_an_extra_yes_and_softer_wording_needs_a_new_check(app):
    draft = checked(app, "It fully stores notes in SQLite.")
    assert (draft["light"], draft["cautions"]) == ("caution", 1)
    with pytest.raises(Refused):
        app.approve(draft["id"], draft["hash"])
    softer = app.use_softer(draft["id"], 0, draft["text"])
    assert softer["text"] == "It stores notes in SQLite."
    assert not softer["checked"]
    with pytest.raises(Refused):
        app.approve(draft["id"], softer["hash"], True)


def test_a_new_check_asks_the_ai_only_about_what_changed(app):
    asked, ai = [], app._make_backend("claude")
    answer = ai.ask
    ai.ask = lambda system, prompt, schema: asked.append(prompt) or answer(system, prompt, schema)
    app._make_backend = lambda name, model=None: ai
    draft = checked(app, "I enjoyed this. It stores notes in SQLite. We love it. It has tests. It fully stores notes in SQLite.")
    first = len(asked)
    last = draft["sentences"][-1]
    app.use_softer(draft["id"], last["start"], draft["text"])
    app.check(draft["id"])
    app.jobs.wait()
    after = app.draft_view(draft["id"])
    assert after["checked"] and after["hash"] != draft["hash"]
    assert 1 <= len(asked) - first <= 2  # cutting the new text, and the one new sentence
    with pytest.raises(Refused):  # a yes for the old words is worth nothing
        app.approve(draft["id"], draft["hash"], True)


def test_vouching_is_saved_and_stays_amber(app):
    draft = checked(app, "My aunt brought cake on Sunday.")
    after = app.confirm(draft["id"], "My aunt brought cake on Sunday.", draft["hash"])
    assert (after["light"], after["stops"]) == ("caution", [])
    assert "My aunt" in (app.data / "confirmed.txt").read_text(encoding="utf-8")
    assert checked(app, "My aunt brought cake on Sunday.")["light"] == "caution"


@pytest.mark.parametrize("word, error", [("LIMIT", "limit"), ("MISSING", "missing"), ("SIGNIN", "signin"), ("BROKEN", "ai")])
def test_problems_are_said_in_plain_words(app, word, error):
    job = checked(app, f"{word} is in this post.")["job"]
    assert (job["state"], job["error"]) == ("failed", error)
    assert len(job["message"]) > 20


def test_only_one_job_at_a_time_and_it_can_be_stopped():
    import threading
    jobs, gate = Jobs(), threading.Event()

    def work(job):
        gate.wait(5)
        job.progress("next")

    job = jobs.start("check", 1, work)
    with pytest.raises(Busy):
        jobs.start("check", 2, work)
    job.stop()
    gate.set()
    jobs.wait()
    assert job.error == "stopped"
    jobs.start("check", 3, lambda job: (_ for _ in ()).throw(NotSignedIn("x")))
    jobs.wait()
    assert jobs.view()["error"] == "signin"


def test_too_long_or_empty_is_refused(app):
    for text in ("", "  ", "x" * 3001):
        with pytest.raises(ValueError):
            app.new_draft(text, ["someone/toy"])
    with pytest.raises(ValueError):
        app.new_draft("Hi there.", ["../../etc"])


def test_the_exam_never_shows_the_checkers_answer(tmp_path, toy, fake):
    from bellproof import exam
    folder = tmp_path / "exam"
    exam.add_line(folder / "claims.jsonl", {"id": "c1", "repo": "someone/toy", "claim": "It keeps 40 notes", "half": "practice"})
    app = make_app(tmp_path, delay=0, toy=toy, linkedin=fake.client())
    exam.add_line(app.data / "runs" / "claude-haiku.jsonl",
                  {"id": "c1", "fingerprint": exam.fingerprint("It keeps 40 notes"), "verdict": "not_found"})
    assert app.exam_list()["claims"] == [
        {"id": "c1", "repo": "someone/toy", "claim": "It keeps 40 notes", "answer": "", "evidence": ""}]
    assert "app.py" in app.exam_places("c1")["files"]
    assert app.exam_search("c1", "MAX_NOTES")["hits"][0]["line"] == 3
    with pytest.raises(KeyError):
        app.exam_file("c1", "../data/app.db")
    with pytest.raises(ValueError):
        app.exam_answer("c1", "backed", "nope.py")
    assert app.exam_answer("c1", "backed", "app.py")["claims"][0]["answer"] == "backed"
    app.close()
