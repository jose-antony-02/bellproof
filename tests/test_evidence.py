import pytest

from bellproof.evidence import chunk_file, kind_of, parse_repo


def test_search_finds_the_right_file(index):
    assert "app.py" in [s.path for s in index.search("It saves a note to the database")]


def test_commits_are_evidence(index):
    assert any(s.kind == "commit" for s in index.search("added a limit for note saving"))


def test_file_list_names_every_file(index):
    assert "tests/test_app.py" in index.listing_source().text


def test_long_files_are_cut_with_overlap():
    chunks = chunk_file("a.py", "\n".join(str(n) for n in range(100)))
    assert chunks[0].ref == "a.py:1-30"
    assert chunks[1].ref == "a.py:23-52"
    assert chunks[-1].text.endswith("99")


def test_kinds():
    assert kind_of("tests/test_a.py") == "test"
    assert kind_of("README.md") == "docs"
    assert kind_of("src/a.py") == "code"


@pytest.mark.parametrize("spec", ["../x", "a/..", "a/-x", "a", "https://x/y", "a/b/c"])
def test_bad_repo_names_are_refused(spec):
    with pytest.raises(ValueError):
        parse_repo(spec)
