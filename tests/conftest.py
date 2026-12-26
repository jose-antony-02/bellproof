import pytest

from bellproof.evidence import RepoIndex

from .fakes import make_repo


@pytest.fixture(scope="session")
def toy(tmp_path_factory):
    """Read only: one repo is shared by all tests, because making one is slow."""
    return make_repo(tmp_path_factory.mktemp("repos") / "toy")


@pytest.fixture
def index(toy):
    return RepoIndex.from_folders({"someone/toy": toy})
