import pytest

from bellproof.evidence import RepoIndex

from .fakes import make_repo


@pytest.fixture
def toy(tmp_path):
    return make_repo(tmp_path / "toy")


@pytest.fixture
def index(toy):
    return RepoIndex.from_folders({"someone/toy": toy})
