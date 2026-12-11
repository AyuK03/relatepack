"""Tests for the store opener (P1.1)."""

import pytest
import relate

from relatepack.store import open_store

IDS = "MATCH (n:Entity) RETURN n.id AS id ORDER BY id"


def ids(path):
    db = open_store(path)
    try:
        return [row["id"] for row in db.execute(IDS).fetchall()]
    finally:
        db.close()


@pytest.fixture
def store(tmp_path):
    path = tmp_path / "store.rl"
    db = relate.connect(str(path))
    db.execute("CREATE (:Entity:Service {id: 'svc-a'})")
    db.close()
    return path


MISSING_PATH_AND_MEMORY_ARE_REFUSED_AND_NOTHING_IS_CREATED = [True, False]


def test_missing_path_and_memory_are_refused_and_nothing_is_created(tmp_path, subtests):
    for read_only in MISSING_PATH_AND_MEMORY_ARE_REFUSED_AND_NOTHING_IS_CREATED:
        with subtests.test(read_only=read_only):
            for path in (tmp_path / "missing.rl", ":memory:"):
                with pytest.raises(FileNotFoundError, match="store not found"):
                    open_store(path, read_only=read_only)
            assert list(tmp_path.iterdir()) == []


def test_store_read_only_and_writable(store, subtests):
    with subtests.test("read from str path"):
        assert ids(str(store)) == ["svc-a"]

    with subtests.test("default open refuses writes"):
        before = store.read_bytes()
        db = open_store(store)
        try:
            with pytest.raises(relate.Error, match="read.only"):
                db.execute("CREATE (:Entity:Service {id: 'svc-b'})")
        finally:
            db.close()
        assert store.read_bytes() == before

    # Writable open mutates the store, so it runs last.
    with subtests.test("writable open keeps changes"):
        db = open_store(store, read_only=False)
        db.execute("CREATE (:Entity:Service {id: 'svc-b'})")
        db.close()
        assert ids(store) == ["svc-a", "svc-b"]
