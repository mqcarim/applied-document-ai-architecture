"""Tests for the hash-chained ledger (all data synthetic)."""

import json
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from docai_patterns.ledger import GENESIS, Ledger, LedgerError, main, row_hash, verify_file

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
    result = verify_file(str(db))
    assert result.ok and result.checked == 3 and result.first_bad_seq is None


def test_empty_ledger_is_reported_as_empty_and_not_ok(tmp_path):
    db = tmp_path / "e.db"
    with Ledger(str(db)) as ledger:
        assert ledger.head() == GENESIS
    result = verify_file(str(db))
    assert result.empty and not result.ok and result.checked == 0
    assert result.reason == "EMPTY: 0 rows"
    assert verify_file(str(db), allow_empty=True).ok


def test_verify_never_creates_a_file(tmp_path):
    missing = tmp_path / "nope.db"
    with pytest.raises(LedgerError, match="not found"):
        verify_file(str(missing))
    assert not missing.exists()


def test_verify_never_creates_a_table(tmp_path):
    db = tmp_path / "other.db"
    sqlite3.connect(db).close()
    before = db.read_bytes()
    with pytest.raises(LedgerError, match="no ledger table"):
        verify_file(str(db))
    assert db.read_bytes() == before


def test_verify_opens_read_only(tmp_path):
    db = tmp_path / "l.db"
    build(db, [("call", {"n": 1})])
    before = db.read_bytes()
    assert verify_file(str(db)).ok
    assert db.read_bytes() == before


def test_cli_missing_file_and_missing_table_exit_nonzero(tmp_path, capsys):
    assert main(["verify", str(tmp_path / "nope.db")]) == 2
    assert "not found" in capsys.readouterr().out
    plain = tmp_path / "plain.db"
    sqlite3.connect(plain).close()
    assert main(["verify", str(plain)]) == 2
    assert "no ledger table" in capsys.readouterr().out


def test_cli_empty_ledger_fails_unless_allowed(tmp_path, capsys):
    db = tmp_path / "e.db"
    Ledger(str(db)).close()
    assert main(["verify", str(db)]) == 1
    assert "EMPTY: 0 rows" in capsys.readouterr().out
    assert main(["verify", str(db), "--allow-empty"]) == 0
    assert "EMPTY: 0 rows" in capsys.readouterr().out


def test_two_connections_appending_interleaved_keep_one_contiguous_chain(tmp_path):
    db = str(tmp_path / "l.db")
    tick = iter(range(10_000))
    clock = lambda: f"t{next(tick)}"  # noqa: E731
    with Ledger(db, clock=clock) as one, Ledger(db, clock=clock) as two:
        for i in range(3):
            one.append("call", {"w": 1, "i": i})
            two.append("call", {"w": 2, "i": i})
    with raw(Path(db)) as c:
        seqs = [r[0] for r in c.execute("SELECT seq FROM ledger ORDER BY seq")]
    assert seqs == [1, 2, 3, 4, 5, 6]
    result = verify_file(db)
    assert result.ok and result.checked == 6


def test_a_writer_cannot_read_the_tail_then_lose_it_to_another_writer(tmp_path):
    """The read of the last row and the insert happen in one write transaction."""
    db = str(tmp_path / "l.db")
    other = Ledger(db, timeout=0.05)
    fired = []

    def clock():  # runs while the first writer holds its transaction
        if not fired:
            fired.append(1)
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                other.append("intruder", {})
        return "t0"

    with Ledger(db, clock=clock) as first:
        first.append("call", {})
    other.close()
    assert fired and verify_file(db).ok


def test_seq_cannot_be_duplicated(tmp_path):
    db = tmp_path / "l.db"
    build(db, [("call", {"n": 1})])
    with pytest.raises(sqlite3.IntegrityError), raw(db) as c:
        c.execute(
            "INSERT INTO ledger VALUES (1, 't', 'k', '{}', ?, ?, ?)", ("a" * 64, "b" * 64, "c" * 64)
        )


def test_row_hash_is_the_documented_encoding_and_covers_every_field():
    import hashlib

    args = (7, "t7", "call", "a" * 64, "b" * 64)
    expected = hashlib.sha256(json.dumps(list(args), separators=(",", ":")).encode()).hexdigest()
    assert row_hash(*args) == expected
    for i, other in enumerate([8, "t8", "kind", "c" * 64, "d" * 64]):
        changed = (*args[:i], other, *args[i + 1 :])
        assert row_hash(*changed) != row_hash(*args), f"field {i} not covered"


def test_stored_row_hash_covers_seq(tmp_path):
    db = tmp_path / "l.db"
    build(db, [("call", {"n": 1})])
    with raw(db) as c:
        ts, kind, sha, prev, stored = c.execute(
            "SELECT ts, kind, payload_sha256, prev_hash, row_hash FROM ledger"
        ).fetchone()
    assert stored == row_hash(1, ts, kind, sha, prev)
    assert stored != row_hash(2, ts, kind, sha, prev)


def test_deleted_row_with_relinked_hashes_is_caught_by_the_sequence_check(tmp_path):
    """Row 2 removed and row 3 rewritten (prev_hash and row_hash recomputed) so that the hash
    chain is internally consistent. Only the gap in seq (1, 3) reveals the deletion."""
    db = tmp_path / "l.db"
    build(db, [("call", {"n": i}) for i in range(3)])
    with raw(db) as c:
        first_hash = c.execute("SELECT row_hash FROM ledger WHERE seq = 1").fetchone()[0]
        ts, kind, sha = c.execute(
            "SELECT ts, kind, payload_sha256 FROM ledger WHERE seq = 3"
        ).fetchone()
        c.execute("DELETE FROM ledger WHERE seq = 2")
        c.execute(
            "UPDATE ledger SET prev_hash = ?, row_hash = ? WHERE seq = 3",
            (first_hash, row_hash(3, ts, kind, sha, first_hash)),
        )
    result = verify_file(str(db))
    assert not result.ok and result.first_bad_seq == 2
    assert "sequence" in (result.reason or "")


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
    result = verify_file(str(db))
    assert not result.ok and result.first_bad_seq == 2


def test_deleted_row_detected(tmp_path):
    db = tmp_path / "l.db"
    build(db, [("call", {"n": i}) for i in range(4)])
    with raw(db) as c:
        c.execute("DELETE FROM ledger WHERE seq=2")
    assert verify_file(str(db)).first_bad_seq == 2


def test_reordered_rows_detected(tmp_path):
    db = tmp_path / "l.db"
    build(db, [("call", {"n": i}) for i in range(4)])
    swap_rows(db, 2, 3)
    assert verify_file(str(db)).first_bad_seq == 2


@pytest.mark.parametrize(
    ("column", "value"),
    [("ts", "t-forged"), ("kind", "forged"), ("payload_sha256", "b" * 64), ("prev_hash", "c" * 64)],
)
def test_editing_any_single_field_is_detected(tmp_path, column, value):
    db = tmp_path / "l.db"
    build(db, [("call", {"n": i}) for i in range(3)])
    with raw(db) as c:
        c.execute(f"UPDATE ledger SET {column}=? WHERE seq=2", (value,))
    assert verify_file(str(db)).first_bad_seq == 2


def test_edited_hash_detected(tmp_path):
    db = tmp_path / "l.db"
    build(db, [("call", {"n": i}) for i in range(3)])
    with raw(db) as c:
        c.execute("UPDATE ledger SET row_hash=? WHERE seq=1", ("f" * 64,))
    assert verify_file(str(db)).first_bad_seq == 1


def test_tail_truncation_is_not_detected_without_an_anchor(tmp_path):
    """Documents the limit: tamper-evident, not tamper-proof."""
    db = tmp_path / "l.db"
    build(db, [("call", {"n": i}) for i in range(3)])
    with Ledger(str(db)) as ledger:
        anchored = ledger.head()
    with raw(db) as c:
        c.execute("DELETE FROM ledger WHERE seq=3")
    assert verify_file(str(db)).ok
    with Ledger(str(db)) as ledger:
        assert ledger.head() != anchored  # only an external anchor reveals it


def swap_rows(db: Path, a: int, b: int) -> None:
    with raw(db) as c:
        ra = c.execute("SELECT * FROM ledger WHERE rowid=?", (a,)).fetchone()
        rb = c.execute("SELECT * FROM ledger WHERE rowid=?", (b,)).fetchone()
        # seq is the primary key, so swap everything except it
        sql = "UPDATE ledger SET ts=?,kind=?,payload_json=?,payload_sha256=?,"
        sql += "prev_hash=?,row_hash=? WHERE rowid=?"
        c.execute(sql, (*rb[1:], a))
        c.execute(sql, (*ra[1:], b))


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
        result = verify_file(str(db))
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
    result = verify_file(str(db))
    assert not result.ok and result.first_bad_seq == 3


def test_removed_row_re_sequenced_and_rehashed_is_caught_only_by_the_prev_hash_link(tmp_path):
    """Row 2 deleted, row 3 renumbered to seq 2 and its row_hash recomputed. seq is contiguous,
    every payload hash and row hash is valid; the one thing wrong is that row 2's prev_hash
    names a row that no longer exists."""
    db = tmp_path / "l.db"
    build(db, [("call", {"n": i}) for i in range(3)])
    with raw(db) as c:
        ts, kind, sha, prev = c.execute(
            "SELECT ts, kind, payload_sha256, prev_hash FROM ledger WHERE seq = 3"
        ).fetchone()
        c.execute("DELETE FROM ledger WHERE seq = 2")
        c.execute(
            "UPDATE ledger SET seq = 2, row_hash = ? WHERE seq = 3",
            (row_hash(2, ts, kind, sha, prev),),
        )
    result = verify_file(str(db))
    assert not result.ok and result.first_bad_seq == 2
    assert "prev_hash" in (result.reason or "")


def test_no_other_writer_can_take_the_write_lock_between_reading_the_tail_and_inserting(tmp_path):
    """Behavioural, via the clock hook: it runs after append has read the tail and before it
    inserts. A second connection trying to start its own write transaction at that moment
    must be refused, otherwise it could read the same tail and fork the chain."""
    db = str(tmp_path / "l.db")
    with Ledger(db) as seed:
        seed.append("call", {})
    intruder = sqlite3.connect(db, timeout=0, isolation_level=None)
    outcome: list[str] = []

    def clock():
        try:
            intruder.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            outcome.append(str(exc))
        else:
            outcome.append("acquired")
            intruder.execute("ROLLBACK")
        return "t1"

    with Ledger(db, clock=clock) as writer:
        writer.append("call", {})
    intruder.close()
    assert outcome == ["database is locked"]
    assert verify_file(db).ok
