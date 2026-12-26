import pytest

from bellproof.checker import Checker

from .fakes import FakeBackend, verdict


def check(index, claim, answer, **options):
    return Checker(index, FakeBackend(answer), ["someone/toy"], **options).check(claim)


def test_backed_with_a_real_quote(index):
    result = check(index, "It keeps at most 40 notes", verdict("backed", "MAX_NOTES = 40"))
    assert (result.verdict, result.strength) == ("backed", "code")
    assert result.ref.startswith("app.py:")


def test_made_up_quote_is_blocked(index):
    result = check(index, "It syncs to the cloud", verdict("backed", "def sync_to_cloud():"))
    assert result.verdict == "not_found"
    assert result.ai_verdict == "backed"


def test_wrong_number_is_blocked(index):
    result = check(index, "It keeps at most 400 notes", verdict("backed", "MAX_NOTES = 40"))
    assert result.verdict == "not_found"
    assert "400" in result.reason


def test_wrong_name_is_blocked(index):
    result = check(index, "It stores notes in Redis", verdict("backed", "stores notes in SQLite"))
    assert result.verdict == "not_found"
    assert "Redis" in result.reason


def test_too_strong_keeps_the_softer_wording(index):
    answer = verdict("too_strong", "def test_save_note():", softer="It has a test for saving.")
    assert check(index, "It is fully tested", answer).softer == "It has a test for saving."


def test_opinion_with_a_number_is_not_an_opinion(index):
    assert check(index, "I think it is 10 times faster", verdict("opinion")).verdict == "not_found"
    assert check(index, "I enjoyed this one", verdict("opinion")).verdict == "opinion"


def test_your_confirmation_fills_gaps_only(index):
    claim = "I use it every day."
    assert check(index, claim, verdict("not_found"), confirmed=[claim]).verdict == "user_confirmed"
    against = verdict("contradicted", "tests/test_app.py")
    assert check(index, claim, against, confirmed=[claim]).verdict == "contradicted"


def test_evidence_is_fenced_off_as_data(index):
    fake = FakeBackend(verdict("not_found"))
    Checker(index, fake).check("It stores notes")
    assert "<evidence id=\"1\"" in fake.prompts[0]
    assert fake.prompts[0].endswith("<claim>It stores notes</claim>")
