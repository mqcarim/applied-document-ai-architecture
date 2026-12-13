"""Tests for the hash-chained ledger (all data synthetic)."""

import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from docai_patterns.ledger import GENESIS, Ledger, main

events = st.lists(
    st.tuples(
        st.sampled_from(["call", "decision", "write"]),
        st.dictionaries(st.text(max_size=5), st.integers() | st.text(max_size=8), max_size=3),
    ),
    min_size=2,
    max_size=8,
)


def build(path: Path, items) -> None:
    tick = iter(range(10_000))
    with Ledger(str(path), clock=lambda: f"t{next(tick)}", durable=False) as ledger:
        for kind, payload in items:
            ledger.append(kind, payload)


@contextmanager
def raw(path: Path):
    conn = sqlite3.connect(path)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def test_intact_chain_verifies(tmp_path):
    db = tmp_path / "l.db"
    build(db, [("call", {"n": 1}), ("decision", {"n": 2}), ("write", {})])
    with Ledger(str(db)) as ledger:
        result = ledger.verify()
    assert result.ok and result.checked == 3 and result.first_bad_seq is None


def test_empty_ledger_verifies_and_head_is_genesis(tmp_path):
    with Ledger(str(tmp_path / "e.db")) as ledger:
        assert ledger.verify().ok
        assert ledger.head() == GENESIS


def test_first_row_chains_from_genesis(tmp_path):
    db = tmp_path / "l.db"
    build(db, [("call", {})])
    with raw(db) as c:
        assert c.execute("SELECT prev_hash FROM ledger").fetchone()[0] == GENESIS


def test_payload_tamper_detected(tmp_path):
    db = tmp_path / "l.db"
    build(db, [("call", {"n": 1}), ("call", {"n": 2}), ("call", {"n": 3})])
    with raw(db) as c:
        c.execute("UPDATE ledger SET payload_json='{\"n\":99}' WHERE seq=2")
    with Ledger(str(db)) as ledger:
        result = ledger.verify()
    assert not result.ok and result.first_bad_seq == 2


def test_deleted_row_detected(tmp_path):
    db = tmp_path / "l.db"
    build(db, [("call", {"n": i}) for i in range(4)])
    with raw(db) as c:
        c.execute("DELETE FROM ledger WHERE seq=2")
    with Ledger(str(db)) as ledger:
        assert ledger.verify().first_bad_seq == 2


def test_reordered_rows_detected(tmp_path):
    db = tmp_path / "l.db"
    build(db, [("call", {"n": i}) for i in range(4)])
    swap_rows(db, 2, 3)
    with Ledger(str(db)) as ledger:
        assert ledger.verify().first_bad_seq == 2


@pytest.mark.parametrize(
    ("column", "value"),
    [("ts", "t-forged"), ("kind", "forged"), ("payload_sha256", "b" * 64), ("prev_hash", "c" * 64)],
)
def test_editing_any_single_field_is_detected(tmp_path, column, value):
    db = tmp_path / "l.db"
    build(db, [("call", {"n": i}) for i in range(3)])
    with raw(db) as c:
        c.execute(f"UPDATE ledger SET {column}=? WHERE seq=2", (value,))
    with Ledger(str(db)) as ledger:
        assert ledger.verify().first_bad_seq == 2


def test_edited_hash_detected(tmp_path):
    db = tmp_path / "l.db"
    build(db, [("call", {"n": i}) for i in range(3)])
    with raw(db) as c:
        c.execute("UPDATE ledger SET row_hash=? WHERE seq=1", ("f" * 64,))
    with Ledger(str(db)) as ledger:
        assert ledger.verify().first_bad_seq == 1


def test_tail_truncation_is_not_detected_without_an_anchor(tmp_path):
    """Documents the limit: tamper-evident, not tamper-proof."""
    db = tmp_path / "l.db"
    build(db, [("call", {"n": i}) for i in range(3)])
    with Ledger(str(db)) as ledger:
        anchored = ledger.head()
    with raw(db) as c:
        c.execute("DELETE FROM ledger WHERE seq=3")
    with Ledger(str(db)) as ledger:
        assert ledger.verify().ok
        assert ledger.head() != anchored  # only an external anchor reveals it


def swap_rows(db: Path, a: int, b: int) -> None:
    with raw(db) as c:
        ra = c.execute("SELECT * FROM ledger WHERE rowid=?", (a,)).fetchone()
        rb = c.execute("SELECT * FROM ledger WHERE rowid=?", (b,)).fetchone()
        sql = "UPDATE ledger SET seq=?,ts=?,kind=?,payload_json=?,payload_sha256=?,"
        sql += "prev_hash=?,row_hash=? WHERE rowid=?"
        c.execute(sql, (*rb, a))
        c.execute(sql, (*ra, b))


@settings(max_examples=60, deadline=None)
@given(items=events, data=st.data())
def test_any_single_mutation_is_detected_at_or_before_the_row(items, data):
    n = len(items)
    target = data.draw(st.integers(1, n - 1))  # not the tail row: see truncation test
    mutation = data.draw(st.sampled_from(["payload", "hash", "delete", "swap"]))
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "l.db"
        build(db, items)
        if mutation == "payload":
            with raw(db) as c:
                c.execute("UPDATE ledger SET payload_json='{\"x\":1}' WHERE seq=?", (target,))
                c.execute("UPDATE ledger SET payload_json=payload_json||' ' WHERE seq=?", (target,))
        elif mutation == "hash":
            with raw(db) as c:
                c.execute("UPDATE ledger SET row_hash=? WHERE seq=?", ("a" * 64, target))
        elif mutation == "delete":
            with raw(db) as c:
                c.execute("DELETE FROM ledger WHERE seq=?", (target,))
        else:
            swap_rows(db, target, target + 1)
        with Ledger(str(db)) as ledger:
            result = ledger.verify()
    assert not result.ok
    assert result.first_bad_seq is not None and result.first_bad_seq <= target


def test_cli_demo_then_verify_ok_and_tampered_exits_1(tmp_path, capsys):
    db = str(tmp_path / "demo.db")
    assert main(["demo", db]) == 0
    assert main(["verify", db]) == 0
    with raw(Path(db)) as c:
        c.execute("UPDATE ledger SET kind='forged' WHERE seq=2")
    assert main(["verify", db]) == 1
    assert "first bad seq 2" in capsys.readouterr().out


def test_forged_row_relinked_into_the_chain_is_detected(tmp_path):
    """An attacker rewrites a middle row, recomputes its hash and re-points the next row at it.

    This is caught only because each row's hash covers its own prev_hash: the next row's stored
    hash no longer matches its (edited) fields. Rewriting every later row as well would not be
    caught; that is what anchoring the head hash externally is for.
    """
    import hashlib
    import json

    from docai_patterns.ledger import row_hash

    db = tmp_path / "l.db"
    build(db, [("call", {"n": 1}), ("decision", {"n": 2}), ("write", {"n": 3})])
    with raw(db) as c:
        seq, ts, kind, prev = c.execute(
            "SELECT seq, ts, kind, prev_hash FROM ledger WHERE seq = 2"
        ).fetchone()
        forged = json.dumps({"n": 999}, sort_keys=True, separators=(",", ":"))
        forged_sha = hashlib.sha256(forged.encode("utf-8")).hexdigest()
        forged_hash = row_hash(seq, ts, kind, forged_sha, prev)
        c.execute(
            "UPDATE ledger SET payload_json = ?, payload_sha256 = ?, row_hash = ? WHERE seq = 2",
            (forged, forged_sha, forged_hash),
        )
        c.execute("UPDATE ledger SET prev_hash = ? WHERE seq = 3", (forged_hash,))
    with Ledger(str(db)) as ledger:
        result = ledger.verify()
    assert not result.ok and result.first_bad_seq == 3
