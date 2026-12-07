import relate


def test_relate_in_memory_returns_one():
    conn = relate.connect(":memory:")
    try:
        rows = conn.execute("RETURN 1 AS ok").fetchall()
    finally:
        conn.close()
    assert rows == [{"ok": 1}]
