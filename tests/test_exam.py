from bellproof import exam

from .fakes import FakeBackend, verdict

CLAIMS = [
    {"id": "c1", "repo": "someone/toy", "claim": "It keeps at most 40 notes", "half": "practice"},
    {"id": "c2", "repo": "someone/toy", "claim": "It keeps at most 400 notes", "half": "practice"},
]


def test_changed_wording_needs_a_new_answer(tmp_path):
    out = tmp_path / "a.jsonl"
    exam.add_line(out, {"id": "c1", "fingerprint": exam.fingerprint("old words"), "answer": "backed"})
    assert exam.load_latest(out, CLAIMS, "claim") == {}


def test_a_run_prints_no_verdicts_and_resumes(toy, tmp_path):
    out = tmp_path / "run.jsonl"
    said = []
    fake = FakeBackend(verdict("backed", "MAX_NOTES = 40"))
    for _ in range(2):
        exam.run_exam(CLAIMS, fake, {"someone/toy": toy}, out, say=said.append)
    assert len(exam.read_jsonl(out)) == 2  # no duplicate lines on the second go
    assert not any("backed" in line for line in said)
    run = exam.load_latest(out, CLAIMS, "claim")
    assert run["c2"]["verdict"] == "not_found"  # plain code caught the wrong number


def test_score_counts_both_kinds_of_mistake():
    claims = [{"id": str(n)} for n in range(4)]
    answers = {"0": {"answer": "backed", "evidence": "app.py"}, "1": {"answer": "not_found"},
               "2": {"answer": "contradicted"}, "3": {"answer": "backed"}}
    run = {
        "0": {"verdict": "backed", "ai_verdict": "backed", "searched": ["app.py"]},
        "1": {"verdict": "backed", "ai_verdict": "backed", "searched": []},
        "2": {"verdict": "not_found", "ai_verdict": "backed", "searched": []},
        "3": {"verdict": "too_strong", "ai_verdict": "too_strong", "searched": []},
    }
    result = exam.score(claims, answers, run)
    assert result["false_pass"] == (1, 2)
    assert result["false_block"] == (1, 2)
    assert result["recall_at_5"] == (1, 1)
    assert result["overruled"] == (1, 4)
    assert "PARTIAL" not in exam.report(result, "practice", "fake")


def test_no_answers_means_no_score():
    result = exam.score([{"id": "1"}], {}, {"1": {"verdict": "backed"}})
    assert "No score yet" in exam.report(result, "practice", "fake")


def test_error_bars():
    low, high = exam.wilson(0, 100)
    assert low == 0.0 and 0.03 < high < 0.04
    assert exam.wilson(0, 0) is None


def test_commit_evidence_matches_short_and_long_ids():
    assert exam.same_evidence("commit abc1234def", "commit abc1234")
    assert not exam.same_evidence("commit abc1234", "app.py")


def test_splitting_score():
    posts = [{"id": "p1", "text": "I use Python. I use SQLite."}]
    gold = {"p1": {"claims": ["I use Python.", "I use SQLite."]}}
    fake = FakeBackend({"claims": ["I use Python and SQLite."]})
    found, wanted, _ = exam.score_splitting(posts, gold, fake)
    assert wanted == 2 and found < 2
