import threading

import pytest

from bellproof.evidence import RepoIndex
from bellproof.server import Doors, Server

from .browser import Browser
from .demo import make_app
from .fake_linkedin import Fake
from .fakes import make_repo


@pytest.fixture(scope="session")
def toy(tmp_path_factory):
    """Read only: one repo is shared by all tests, because making one is slow."""
    return make_repo(tmp_path_factory.mktemp("repos") / "toy")


@pytest.fixture
def index(toy):
    return RepoIndex.from_folders({"someone/toy": toy})


@pytest.fixture
def fake():
    """A pretend LinkedIn."""
    made = Fake()
    yield made
    made.shutdown()
    made.server_close()


@pytest.fixture
def server(tmp_path, toy, fake):
    """The real web server on a free port, with a pretend AI behind it."""
    app = make_app(tmp_path, delay=0, toy=toy, linkedin=fake.client())
    made = Server(app, Doors(app.store), ("127.0.0.1", 0))
    made.phone._find = lambda: [{"address": "127.0.0.2", "kind": "home"}]
    threading.Thread(target=made.serve_forever, args=(0.02,), daemon=True).start()
    yield made
    made.phone.off()
    made.shutdown()
    made.server_close()
    app.close()


@pytest.fixture
def laptop(server):
    browser = Browser(server)
    assert browser.open(server.doors.ticket()) == 303
    return browser


@pytest.fixture
def app(tmp_path, toy, fake):
    made = make_app(tmp_path, delay=0, toy=toy, linkedin=fake.client())
    yield made
    made.close()
