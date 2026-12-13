"""Hash-chained, append-only ledger in SQLite.

Illustrates: ../../../docs/agentic-screening-service.md#9-the-hash-chained-audit-ledger

Each row stores a SHA-256 of its payload and a row hash over a canonical encoding of
``(seq, ts, kind, payload_sha256, prev_hash)``. The first row chains from 64 zeros.
Changing, deleting or reordering a row breaks the chain from that point on.

This is tamper-EVIDENT, not tamper-proof. Anyone who can rewrite the whole file can
recompute every hash, and truncating the tail leaves a valid shorter chain. Detecting
that needs the head hash anchored somewhere the writer cannot reach (see ``Ledger.head``).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

GENESIS = "0" * 64

_SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger (
    seq INTEGER NOT NULL,
    ts TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    payload_sha256 TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    row_hash TEXT NOT NULL
)
"""


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def row_hash(seq: int, ts: str, kind: str, payload_sha256: str, prev_hash: str) -> str:
    """Hash of the canonical encoding of the chained fields."""
    return _sha256(_canonical([seq, ts, kind, payload_sha256, prev_hash]))


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    checked: int
    first_bad_seq: int | None = None
    reason: str | None = None


class Ledger:
    def __init__(
        self, path: str, clock: Callable[[], str] = _utc_now, *, durable: bool = True
    ) -> None:
        self._clock = clock
        self._db = sqlite3.connect(path)
        if not durable:  # skip fsync; only for tests and throwaway demos
            self._db.execute("PRAGMA synchronous=OFF")
        self._db.execute(_SCHEMA)
        self._db.commit()

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> Ledger:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def head(self) -> str:
        """Hash of the newest row; publish it externally to anchor the chain."""
        row = self._db.execute("SELECT row_hash FROM ledger ORDER BY rowid DESC LIMIT 1").fetchone()
        return row[0] if row else GENESIS

    def append(self, kind: str, payload: dict[str, Any]) -> str:
        """Append one event and return its row hash."""
        last = self._db.execute(
            "SELECT seq, row_hash FROM ledger ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
        seq, prev = (last[0] + 1, last[1]) if last else (1, GENESIS)
        payload_json = _canonical(payload)
        payload_sha = _sha256(payload_json)
        ts = self._clock()
        digest = row_hash(seq, ts, kind, payload_sha, prev)
        with self._db:
            self._db.execute(
                "INSERT INTO ledger VALUES (?, ?, ?, ?, ?, ?, ?)",
                (seq, ts, kind, payload_json, payload_sha, prev, digest),
            )
        return digest

    def verify(self) -> VerifyResult:
        """Recompute the whole chain in physical order; report the first bad row."""
        rows = self._db.execute(
            "SELECT seq, ts, kind, payload_json, payload_sha256, prev_hash, row_hash"
            " FROM ledger ORDER BY rowid"
        )
        prev = GENESIS
        checked = 0
        for expected_seq, (
            seq,
            ts,
            kind,
            payload_json,
            payload_sha,
            prev_hash,
            stored,
        ) in enumerate(rows, start=1):
            reason = None
            if seq != expected_seq:
                reason = f"sequence break: expected {expected_seq}, found {seq}"
            elif prev_hash != prev:
                reason = "prev_hash does not match the previous row"
            elif _sha256(payload_json) != payload_sha:
                reason = "payload does not match payload_sha256"
            elif row_hash(seq, ts, kind, payload_sha, prev_hash) != stored:
                reason = "row_hash does not match its fields"
            if reason:
                return VerifyResult(False, checked, expected_seq, reason)
            prev = stored
            checked += 1
        return VerifyResult(True, checked)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="docai-ledger")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("verify", help="verify a ledger file").add_argument("path")
    sub.add_parser("demo", help="write a few synthetic events").add_argument("path")
    args = parser.parse_args(argv)

    with Ledger(args.path) as ledger:
        if args.command == "demo":
            ledger.append("model_call", {"model": "synthetic-model", "tokens": 120})
            ledger.append("decision", {"outcome": "REVIEW", "claims": 4})
            ledger.append("write", {"table": "results", "rows": 1})
            print(f"wrote 3 synthetic events; head={ledger.head()}")
            return 0
        result = ledger.verify()
    if result.ok:
        print(f"OK: {result.checked} rows verified")
        return 0
    print(f"BAD: first bad seq {result.first_bad_seq}: {result.reason}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
