from bellproof import claims

from .fakes import FakeBackend


def test_a_dropped_sentence_comes_back():
    text = "I built a note app. It has 10,000 users."
    out = claims.split(text, FakeBackend({"claims": ["I built a note app."]}))
    assert "It has 10,000 users." in out


def test_a_changed_number_brings_the_sentence_back():
    out = claims.split("It holds 400 notes.", FakeBackend({"claims": ["It holds 40 notes."]}))
    assert "It holds 400 notes." in out


def test_good_splits_are_left_alone():
    out = claims.split("I use Python and SQLite.", FakeBackend({"claims": ["I use Python.", "I use SQLite."]}))
    assert out == ["I use Python.", "I use SQLite."]
