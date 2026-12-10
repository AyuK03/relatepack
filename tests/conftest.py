import pytest

from relatepack import d2
from relatepack.cypher import open_fixture


@pytest.fixture
def seed_db():
    db = open_fixture()
    yield db
    db.close()


@pytest.fixture(scope="session")
def d2_build(tmp_path_factory):
    """Build D2 once per test run (about 2 s): the store's path and the counts the build returned."""
    if not d2.SOURCE.exists():
        pytest.skip("data/external/d2/graph.cypher is missing")
    path = tmp_path_factory.mktemp("d2") / "d2_docs.rl"
    return path, d2.build(store=path)
