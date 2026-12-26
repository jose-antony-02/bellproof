from bellproof import facts


def test_quote_must_really_be_there():
    assert facts.quote_in("MAX_NOTES  =  40", "x\nMAX_NOTES = 40\n")
    assert not facts.quote_in("MAX_NOTES = 400", "MAX_NOTES = 40")
    assert not facts.quote_in("= 40", "MAX_NOTES = 40")  # too short to mean anything


def test_numbers_in_words_and_digits():
    assert facts.numbers("three tables, 1,200 rows, version 1.2.1") == {"3", "1200", "1.2.1"}
    assert facts.missing_numbers("It holds 400 notes", "MAX_NOTES = 40") == ["400"]
    assert facts.missing_numbers("It has five checks", "5 checks") == []


def test_names():
    assert facts.names("I built it with SQLite and Docker") == {"SQLite", "Docker"}
    assert facts.names("The app uses redis") == {"redis"}
    assert facts.names("Every note is saved.") == set()
    assert facts.missing_names("It uses Redis", "import sqlite3") == ["Redis"]
    assert facts.missing_names("Written in Python", facts.languages(["a.py"])) == []
