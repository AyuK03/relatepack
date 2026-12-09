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


@pytest.mark.parametrize("read_only", [True, False])
def test_missing_path_is_refused_and_nothing_is_created(tmp_path, read_only):
    with pytest.raises(FileNotFoundError, match="store not found"):
        open_store(tmp_path / "missing.rl", read_only=read_only)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("read_only", [True, False])
def test_memory_is_not_a_store_path(read_only):
    with pytest.raises(FileNotFoundError, match="store not found"):
        open_store(":memory:", read_only=read_only)


@pytest.mark.parametrize("kind", [str, lambda path: path], ids=["str", "Path"])
def test_existing_store_can_be_read(store, kind):
    assert ids(kind(store)) == ["svc-a"]


def test_default_open_refuses_writes(store):
    before = store.read_bytes()
    db = open_store(store)
    try:
        with pytest.raises(relate.Error, match="read.only"):
            db.execute("CREATE (:Entity:Service {id: 'svc-b'})")
    finally:
        db.close()
    assert store.read_bytes() == before


def test_writable_open_keeps_changes(store):
    db = open_store(store, read_only=False)
    db.execute("CREATE (:Entity:Service {id: 'svc-b'})")
    db.close()
    assert ids(store) == ["svc-a", "svc-b"]
