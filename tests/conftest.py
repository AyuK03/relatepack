import pytest

from relatepack.cypher import open_fixture


@pytest.fixture
def seed_db():
    db = open_fixture()
    yield db
    db.close()
