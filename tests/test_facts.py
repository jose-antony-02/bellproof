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


def test_a_web_address_claims_nothing():
    claim = "Echo is at https://github.com/some-one-02/Echo-Reminders"
    assert facts.missing_numbers(claim, "") == []
    assert facts.missing_names("The code is on www.example.com/BigCorp", "") == []
    assert facts.missing_numbers("It has 40 users, see https://example.com/7", "") == ["40"]


def test_emoji_numbers_are_bullets():
    assert facts.numbers("1️⃣ Test 40 notes") == {"40"}


def test_a_version_number_does_not_hide_a_name():
    assert facts.missing_names("It uses SQLite", "import sqlite3") == []
    assert facts.missing_names("It uses SQLite", "import mysqlite3") == ["SQLite"]
    assert facts.missing_names("It uses AWS", "aws2go") == ["AWS"]


def test_more_than_one_csv_is_still_csv():
    assert facts.missing_names("Reading CSVs and PDFs is familiar.", "import csv") == ["PDFs"]
    assert facts.missing_names("I use AWS.", "aw") == ["AWS"]
