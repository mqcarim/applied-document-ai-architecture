"""Contract tests for the ledger: the byte-level encoding, the reasons the verifier reports,
the command-line interface, and the failure paths (all data synthetic).

These complement test_ledger.py, which covers the chain-integrity properties.
"""

import hashlib
import re
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from docai_patterns.ledger import GENESIS, Ledger, LedgerError, main, verify_file

HEX64 = re.compile(r"[0-9a-f]{64}")


def rows(path: Path) -> list[tuple]:
    conn = sqlite3.connect(path)
    try:
        return conn.execute(
            "SELECT seq, kind, payload_json, payload_sha256, prev_hash, row_hash"
            " FROM ledger ORDER BY seq"
        ).fetchall()
    finally:
        conn.close()


def ts_column(path: Path) -> list[tuple]:
    conn = sqlite3.connect(path)
    try:
        return conn.execute("SELECT ts FROM ledger").fetchall()
    finally:
        conn.close()


def update(path: Path, sql: str, params: tuple = ()) -> None:
    conn = sqlite3.connect(path)
    try:
        with conn:
            conn.execute(sql, params)
    finally:
        conn.close()


def three_row_ledger(path: Path) -> None:
    tick = iter(range(100))
    with Ledger(str(path), clock=lambda: f"t{next(tick)}", durable=False) as ledger:
        for n in range(3):
            ledger.append("call", {"n": n})


# --- the stored encoding is part of the on-disk format ---------------------------------


def test_payload_is_stored_as_sorted_compact_ascii_json_and_hashed_as_utf8(tmp_path):
    db = tmp_path / "l.db"
    with Ledger(str(db), clock=lambda: "t0", durable=False) as ledger:
        ledger.append("call", {"b": 1, "a": {"y": 2, "x": [1, "é"]}})
    [(_, _, payload_json, payload_sha, _, _)] = rows(db)
    # keys sorted at every level, no spaces, non-ASCII escaped
    assert payload_json == '{"a":{"x":[1,"\\u00e9"],"y":2},"b":1}'
    assert payload_sha == hashlib.sha256(payload_json.encode("utf-8")).hexdigest()


def test_key_order_of_the_payload_does_not_change_the_row_hash(tmp_path):
    hashes = []
    for name, payload in (("one", {"a": 1, "b": 2}), ("two", {"b": 2, "a": 1})):
        with Ledger(str(tmp_path / f"{name}.db"), clock=lambda: "t0", durable=False) as ledger:
            hashes.append(ledger.append("call", payload))
    assert hashes[0] == hashes[1]


def test_default_clock_stamps_timezone_aware_utc_timestamps(tmp_path):
    db = tmp_path / "l.db"
    before = datetime.now(UTC)
    with Ledger(str(db), durable=False) as ledger:
        ledger.append("call", {})
    [(stamp_text,)] = [(r[0],) for r in ts_column(db)]
    stamp = datetime.fromisoformat(stamp_text)
    assert stamp.utcoffset() == timedelta(0)
    assert before <= stamp <= datetime.now(UTC)


# --- verifier reasons are what an auditor reads ----------------------------------------


@pytest.mark.parametrize(
    ("tamper", "reason"),
    [
        (
            "UPDATE ledger SET prev_hash = '" + "f" * 64 + "' WHERE seq = 2",
            "prev_hash does not match the previous row",
        ),
        (
            "UPDATE ledger SET payload_json = '{\"n\":99}' WHERE seq = 2",
            "payload does not match payload_sha256",
        ),
        (
            "UPDATE ledger SET row_hash = '" + "e" * 64 + "' WHERE seq = 2",
            "row_hash does not match its fields",
        ),
        ("DELETE FROM ledger WHERE seq = 2", "sequence break: expected 2, found 3"),
    ],
)
def test_each_kind_of_tampering_is_reported_with_its_own_reason(tmp_path, capsys, tamper, reason):
    db = tmp_path / "l.db"
    three_row_ledger(db)
    update(db, tamper)

    result = verify_file(str(db))
    assert result.ok is False
    assert result.checked == 1  # row 1 passed before row 2 failed
    assert result.first_bad_seq == 2
    assert result.reason == reason

    assert main(["verify", str(db)]) == 1
    assert capsys.readouterr().out.strip() == f"BAD: first bad seq 2: {reason}"


def test_ledger_verify_reports_through_the_open_connection(tmp_path):
    db = str(tmp_path / "l.db")
    with Ledger(db, durable=False) as ledger:
        empty = ledger.verify()
        assert empty.ok is False and empty.empty  # an empty ledger is not OK by default
        assert ledger.verify(allow_empty=True).ok is True
        ledger.append("call", {"n": 1})
        ledger.append("call", {"n": 2})
        result = ledger.verify()
    assert result.ok is True and result.checked == 2 and not result.empty


def test_a_file_that_is_not_a_database_is_an_error_naming_the_path(tmp_path, capsys):
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"this is not a sqlite database\n" * 200)
    with pytest.raises(LedgerError, match="not a readable SQLite database") as caught:
        verify_file(str(junk))
    assert str(junk) in str(caught.value)
    assert main(["verify", str(junk)]) == 2
    assert "ERROR: not a readable SQLite database" in capsys.readouterr().out


# --- append failure paths --------------------------------------------------------------


def test_a_failing_append_rolls_back_and_surfaces_the_original_error(tmp_path):
    db = tmp_path / "l.db"
    calls = []

    def clock() -> str:
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("clock exploded")
        return f"t{len(calls)}"

    with Ledger(str(db), clock=clock, durable=False) as ledger:
        ledger.append("call", {"n": 1})
        with pytest.raises(RuntimeError, match="clock exploded"):  # not a rollback error
            ledger.append("call", {"n": 2})
        # no transaction is left open: the same connection and a second one can both append
        with Ledger(str(db), timeout=0.2, durable=False) as other:
            other.append("call", {"n": 3})
        ledger.append("call", {"n": 4})
    result = verify_file(str(db))
    assert result.ok and result.checked == 3


def test_synchronous_writes_are_on_by_default_and_off_only_when_asked(tmp_path):
    def synchronous(**kwargs) -> int:
        with Ledger(str(tmp_path / "l.db"), **kwargs) as ledger:
            return ledger._db.execute("PRAGMA synchronous").fetchone()[0]

    assert synchronous(durable=False) == 0  # OFF
    assert synchronous() != 0  # the default must fsync
    assert synchronous(durable=True) != 0


def test_the_lock_timeout_is_honoured(tmp_path):
    db = str(tmp_path / "l.db")
    holder = Ledger(db)
    holder._db.execute("BEGIN IMMEDIATE")  # hold the write lock
    try:
        with Ledger(db, timeout=0.05) as waiter:
            started = time.monotonic()
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                waiter.append("call", {})
            assert time.monotonic() - started < 2.0  # nowhere near the 5 s default
    finally:
        holder._db.execute("ROLLBACK")
        holder.close()


# --- command line ----------------------------------------------------------------------


def test_no_subcommand_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main([])
    assert exit_info.value.code == 2
    assert capsys.readouterr().err.startswith("usage: docai-ledger")


def test_help_lists_both_subcommands_and_their_options(capsys, monkeypatch):
    monkeypatch.setenv("COLUMNS", "200")  # keep argparse from wrapping the help text
    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])
    assert exit_info.value.code == 0
    out = capsys.readouterr().out
    assert out.startswith("usage: docai-ledger")
    assert re.search(r"verify\s+verify a ledger file \(read-only\)", out)
    assert re.search(r"demo\s+write a few synthetic events", out)

    with pytest.raises(SystemExit):
        main(["verify", "--help"])
    out = capsys.readouterr().out
    assert out.startswith("usage: docai-ledger verify")
    assert re.search(r"--allow-empty\s+exit 0 for a ledger with 0 rows", out)


def test_demo_writes_three_known_events_and_prints_the_head(tmp_path, capsys):
    db = tmp_path / "demo.db"
    assert main(["demo", str(db)]) == 0
    out = capsys.readouterr().out.strip()
    match = re.fullmatch(r"wrote 3 synthetic events; head=([0-9a-f]{64})", out)
    assert match, out

    stored = rows(db)
    assert [(r[0], r[1], r[2]) for r in stored] == [
        (1, "model_call", '{"model":"synthetic-model","tokens":120}'),
        (2, "decision", '{"claims":4,"outcome":"REVIEW"}'),
        (3, "write", '{"rows":1,"table":"results"}'),
    ]
    assert stored[0][4] == GENESIS
    assert stored[-1][5] == match.group(1)  # the printed head is the last row's hash

    assert main(["verify", str(db)]) == 0
    assert capsys.readouterr().out.strip() == "OK: 3 rows verified"


def test_verify_exit_codes_and_first_line_for_a_healthy_and_a_broken_ledger(tmp_path, capsys):
    good = tmp_path / "good.db"
    three_row_ledger(good)
    assert main(["verify", str(good), "--allow-empty"]) == 0  # --allow-empty only affects 0 rows
    assert capsys.readouterr().out.strip() == "OK: 3 rows verified"

    update(good, "UPDATE ledger SET kind = 'forged' WHERE seq = 3")
    assert main(["verify", str(good)]) == 1
    assert capsys.readouterr().out.startswith("BAD: first bad seq 3:")
