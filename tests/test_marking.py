from bellproof import exam, marking

from .fakes import FakeBackend, verdict

CLAIMS = [
    {"id": "c1", "repo": "someone/toy", "claim": "It keeps at most 40 notes", "half": "practice"},
    {"id": "c2", "repo": "someone/toy", "claim": "It keeps at most 400 notes", "half": "practice"},
]


def answered(*answers):
    """A pretend keyboard that types these in order."""
    queue = list(answers)
    return lambda prompt: queue.pop(0)


def test_marking_saves_your_answers(toy, tmp_path):
    out = tmp_path / "answers.jsonl"
    said = []
    marking.mark(CLAIMS, {"someone/toy": toy}, out,
                 ask=answered("/MAX_NOTES", "1", "app.py", "4", ""), say=said.append)
    done = exam.load_latest(out, CLAIMS, "claim")
    assert (done["c1"]["answer"], done["c1"]["evidence"]) == ("backed", "app.py")
    assert done["c2"]["answer"] == "contradicted"
    assert any("app.py:3" in line for line in said)


def test_marking_resumes_and_can_go_back(toy, tmp_path):
    out = tmp_path / "answers.jsonl"
    folders = {"someone/toy": toy}
    marking.mark(CLAIMS, folders, out, ask=answered("5", "q"), say=lambda s: None)
    marking.mark(CLAIMS, folders, out, ask=answered("3"), say=lambda s: None)
    done = exam.load_latest(out, CLAIMS, "claim")
    assert [done["c1"]["answer"], done["c2"]["answer"]] == ["opinion", "not_found"]


def test_reading_files_stays_inside_the_repo(toy, tmp_path):
    (tmp_path / "secret.txt").write_text("do not show")
    said = []
    marking.show_file(toy, "../secret.txt", ask=answered(), say=said.append)
    assert "do not show" not in "".join(said)
