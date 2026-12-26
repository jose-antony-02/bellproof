import pytest

from bellproof import claims, review
from bellproof.checker import Checker, Result

from .fakes import FakeBackend, verdict


def item(claim, kind, softer=""):
    return {"claim": claim, "verdict": kind, "light": review.LIGHTS[kind], "softer": softer, "reason": ""}


def test_spans_point_at_the_exact_words():
    text = "One thing. Two things!\n\n- a bullet \n• more\n🎉"
    assert [text[a:b] for a, b in claims.spans(text)] == ["One thing.", "Two things!", "a bullet", "more"]


def test_claims_go_under_their_sentence():
    parts = ["I built a notes app in Python.", "It keeps 40 notes and it has tests."]
    under = review.link_claims(parts, ["I built a notes app in Python", "The notes app keeps 40 notes", "The notes app has tests"])
    assert under[0] == ["I built a notes app in Python"]
    assert under[1] == ["The notes app keeps 40 notes", "The notes app has tests"]


def test_a_claim_that_repeats_earlier_words_stays_in_its_place():
    parts = ["I built a data quality engine in Python.", "The rules live in a CSV file.", "I really enjoyed this one."]
    said = ["I built a data quality engine in Python", "The rules live in a CSV file",
            "I really enjoyed building this data quality engine"]
    assert review.link_claims(parts, said) == [[c] for c in said]


def test_no_sentence_is_left_unchecked():
    parts = ["I built a notes app.", "2,000 people use it daily."]
    under = review.link_claims(parts, ["I built a notes app"])
    assert under[1] == ["2,000 people use it daily."]


def test_a_half_covered_sentence_is_also_checked_whole():
    whole = "It stores notes in SQLite and 900 companies trust the product."
    assert whole in review.link_claims([whole], ["It stores notes in SQLite"])[0]


def test_the_worst_claim_decides_the_light():
    done = review.finish([{"start": 0, "end": 1, "claims": [item("a", "backed"), item("b", "not_found")]},
                          {"start": 1, "end": 2, "claims": [item("c", "opinion")]}])
    assert [s["light"] for s in done["sentences"]] == ["stop", "go"]
    assert done["light"] == "stop"
    assert review.worst([]) == "stop"


def test_softer_sentence_keeps_the_good_parts():
    own = [item("It uses SQLite", "backed"), item("It is fully tested", "too_strong", "It has a test"), item("It flies", "not_found")]
    assert review.softer_sentence(own) == "It uses SQLite. It has a test."
    assert review.softer_sentence([item("a", "backed")]) == ""


def test_you_can_vouch_only_where_nothing_was_found():
    check = review.finish([{"start": 0, "end": 1, "claims": [item("a", "not_found"), item("b", "contradicted")]}])
    after = review.confirm(check, "a")
    assert after["sentences"][0]["claims"][0]["verdict"] == "user_confirmed"
    assert after["light"] == "stop"  # b is still contradicted
    with pytest.raises(ValueError):
        review.confirm(check, "b")


def test_a_whole_sentence_is_checked_with_what_came_before(index):
    fake = FakeBackend({"claims": ["It keeps at most 40 notes"]}, verdict("not_found"))
    review.check_text("It keeps at most 40 notes. There is a cost.", Checker(index, fake))
    alone, with_more = sorted(fake.prompts[1:], key=lambda p: "<around>" in p)
    assert "<around>" not in alone
    assert "<around>It keeps at most 40 notes.</around>" in with_more and "never evidence" in with_more


def test_receipt_points_at_the_exact_line(index):
    fake = FakeBackend({"claims": ["It keeps at most 40 notes"]}, verdict("backed", "MAX_NOTES = 40"))
    check = review.check_text("It keeps at most 40 notes.", Checker(index, fake, ["someone/toy"]), {"someone/toy": "abc"})
    claim = check["sentences"][0]["claims"][0]
    assert check["light"] == "go"
    assert claim["url"] == "https://github.com/someone/toy/blob/abc/app.py#L3"


def test_receipt_for_a_commit(index):
    source = next(s for s in index.sources if s.kind == "commit")
    result = Result("x", "backed", "", quote="Add note saving", ref=source.ref, repo=source.repo, path=source.path)
    assert review.receipt_url(result, "abc", source.text).startswith("https://github.com/someone/toy/commit/")
