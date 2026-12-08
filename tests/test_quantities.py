from datetime import UTC, datetime
from fractions import Fraction

import pytest

from relatepack.quantities import find_days, find_quantities, property_quantities


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("1 hour", "3600s"),
        ("3,600 seconds", "3600s"),
        ("one minute", "60 sec"),
        ("0.2 seconds", "200ms"),
        ("1.5h", "90 min"),
        ("99.9 percent", "99.9%"),
        ("2GB", "2000 MB"),
        ("60", "60s"),  # the unit may be left out
    ],
)
def test_same_quantity(a, b):
    ((x,), (y,)) = (find_quantities(a), find_quantities(b))
    assert x.same(y)


@pytest.mark.parametrize(
    ("a", "b"), [("60ms", "60s"), ("60s", "60"), ("1 MB", "1 min"), ("61", "60s")]
)
def test_different_quantity(a, b):
    ((x,), (y,)) = (find_quantities(a), find_quantities(b))
    assert not x.same(y)


def test_names_and_versions_are_not_quantities():
    assert find_quantities("pr-412 v2 qwen2.5 3B N570 1.2.3 one of them") == []
    assert [q.text for q in find_quantities("3600s -> 60s.")] == ["3600s", "60s"]


def test_days():
    when = (datetime(2026, 11, 28, 10, tzinfo=UTC),) * 2
    for text in (
        "2026-11-28",
        "28 November 2026",
        "Nov 28, 2026",
        "November 28th",
        "2026-11-28T10:00Z",
    ):
        (day,) = find_days(text)
        assert day.same(when), text
    for text in ("2026-11-29", "28 Nov 2025", "2026-11-28T11:00:00Z"):
        (day,) = find_days(text)
        assert not day.same(when), text
    assert find_days("2026-13-40, 31 February") == []


def test_properties():
    (timeout,) = property_quantities("timeout_ms", 200)
    assert (timeout.kind, timeout.size) == ("time", Fraction(1, 5))
    assert property_quantities("tier", 0)[0].kind is None
    assert property_quantities("updated_at", "2026-11-28T10:00:00Z") == []
    assert property_quantities("flag", True) == []
    assert len(property_quantities("limits", ["5s", "10s"])) == 2
