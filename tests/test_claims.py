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


def test_list_numbers_are_not_sentences():
    text = "I learned:\n1. Test first\n 2) Keep it small. Then ship.\n→ Rest"
    assert claims.sentences(text) == ["I learned:", "Test first", "Keep it small.", "Then ship.", "Rest"]


def test_a_real_number_is_never_dropped():
    assert claims.sentences("I fixed 12. bugs") == ["I fixed 12.", "bugs"]
    assert claims.sentences("5000. users came\n40.") == ["5000.", "users came", "40."]


def test_short_forms_do_not_end_a_sentence():
    text = "It keeps lists, e.g. shopping. It is small vs. big apps."
    assert claims.sentences(text) == ["It keeps lists, e.g. shopping.", "It is small vs. big apps."]
