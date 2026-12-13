# Surviving mutants

A generated mutation run (`.github/workflows/mutation-score.yml`, mutmut 3 over all of `src/`)
killed **609 of 642** mutants (94.9%). This page lists all 33 survivors and why each is left alive.
32 are equivalent: no input can tell the mutant from the original. One is a tuning constant.
Excluding the equivalent ones, 609 of 610 behaviour-changing mutants are killed.

How the list was made: the first run killed 483 of 641. Each survivor's diff was read and classed
as a gap, equivalent or tuning; the 125 gaps got behavioural tests (a sample of 29 was checked by
hand, mutant applied, test red, reverted, green), and the run was repeated. The triage also found a
real defect: `luhn_valid` crashed on Unicode digits such as `²`, which `str.isdigit()` accepts and
`int()` rejects. It is fixed and tested.

| Function | # | Original | Mutant | Why it survives |
|---|---|---|---|---|
| `ledger._canonical` | 8 | `return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)` | `return json.dumps(value, sort_keys=True, separators=(",", ":"), )` | ensure_ascii=True is json.dumps' default; omitting it changes nothing |
| `ledger._sha256` | 4 | `return hashlib.sha256(text.encode("utf-8")).hexdigest()` | `return hashlib.sha256(text.encode("UTF-8")).hexdigest()` | 'UTF-8' and 'utf-8' are the same codec (alias) |
| `ledger._verify_rows` | 4 | `"SELECT seq, ts, kind, payload_json, payload_sha256, prev_hash, row_hash"` | `"select seq, ts, kind, payload_json, payload_sha256, prev_hash, row_hash"` | SQL keywords, table and column names are case-insensitive in SQLite |
| `ledger._verify_rows` | 5 | `"SELECT seq, ts, kind, payload_json, payload_sha256, prev_hash, row_hash"` | `"SELECT SEQ, TS, KIND, PAYLOAD_JSON, PAYLOAD_SHA256, PREV_HASH, ROW_HASH"` | SQL keywords, table and column names are case-insensitive in SQLite |
| `ledger._verify_rows` | 7 | `" FROM ledger ORDER BY seq"` | `" from ledger order by seq"` | SQL keywords, table and column names are case-insensitive in SQLite |
| `ledger._verify_rows` | 8 | `" FROM ledger ORDER BY seq"` | `" FROM LEDGER ORDER BY SEQ"` | SQL keywords, table and column names are case-insensitive in SQLite |
| `ledger._verify_rows` | 17 | `reason = None` | `reason = ""` | reason = '' vs None: both falsy, only ever tested with `if reason:` before reassignment |
| `ledger.verify_file` | 15 | `"SELECT 1 FROM sqlite_master WHERE type='table' AND name='ledger'"` | `"select 1 from sqlite_master where type='table' and name='ledger'"` | SQL case-insensitive |
| `ledger.Ledger.__init__` | 2 | `timeout: float = 5.0,` | `timeout: float = 6.0,` | **Tuning.** default lock-wait 5.0 -> 6.0 s: arbitrary tuning constant; pinning it would only restate the number |
| `ledger.Ledger.__init__` | 9 | `self._db = sqlite3.connect(path, timeout=timeout, isolation_level=None)` | `self._db = sqlite3.connect(path, timeout=timeout, )` | legacy isolation_level only adds implicit BEGIN before DML when no transaction is open; append always issues explicit BEGIN IMMEDIATE/COMMIT/ROLLBACK first. Full suite incl. concurrency tests stays green |
| `ledger.Ledger.__init__` | 13 | `self._db.execute("PRAGMA synchronous=OFF")` | `self._db.execute("pragma synchronous=off")` | PRAGMA name/value are case-insensitive |
| `ledger.Ledger.__init__` | 14 | `self._db.execute("PRAGMA synchronous=OFF")` | `self._db.execute("PRAGMA SYNCHRONOUS=OFF")` | PRAGMA name/value are case-insensitive |
| `ledger.Ledger.head` | 4 | `row = self._db.execute("SELECT row_hash FROM ledger ORDER BY seq DESC LIMIT 1").fetchone()` | `row = self._db.execute("select row_hash from ledger order by seq desc limit 1").fetchone()` | SQL case-insensitive |
| `ledger.Ledger.head` | 5 | `row = self._db.execute("SELECT row_hash FROM ledger ORDER BY seq DESC LIMIT 1").fetchone()` | `row = self._db.execute("SELECT ROW_HASH FROM LEDGER ORDER BY SEQ DESC LIMIT 1").fetchone()` | SQL case-insensitive |
| `ledger.Ledger.append` | 7 | `self._db.execute("BEGIN IMMEDIATE")` | `self._db.execute("begin immediate")` | SQL statement text changed only in letter case (BEGIN/SELECT/INSERT/COMMIT/ROLLBACK are case-insensitive) |
| `ledger.Ledger.append` | 11 | `"SELECT seq, row_hash FROM ledger ORDER BY seq DESC LIMIT 1"` | `"select seq, row_hash from ledger order by seq desc limit 1"` | SQL statement text changed only in letter case (BEGIN/SELECT/INSERT/COMMIT/ROLLBACK are case-insensitive) |
| `ledger.Ledger.append` | 12 | `"SELECT seq, row_hash FROM ledger ORDER BY seq DESC LIMIT 1"` | `"SELECT SEQ, ROW_HASH FROM LEDGER ORDER BY SEQ DESC LIMIT 1"` | SQL statement text changed only in letter case (BEGIN/SELECT/INSERT/COMMIT/ROLLBACK are case-insensitive) |
| `ledger.Ledger.append` | 38 | `"INSERT INTO ledger VALUES (?, ?, ?, ?, ?, ?, ?)",` | `"insert into ledger values (?, ?, ?, ?, ?, ?, ?)",` | SQL statement text changed only in letter case (BEGIN/SELECT/INSERT/COMMIT/ROLLBACK are case-insensitive) |
| `ledger.Ledger.append` | 39 | `"INSERT INTO ledger VALUES (?, ?, ?, ?, ?, ?, ?)",` | `"INSERT INTO LEDGER VALUES (?, ?, ?, ?, ?, ?, ?)",` | SQL statement text changed only in letter case (BEGIN/SELECT/INSERT/COMMIT/ROLLBACK are case-insensitive) |
| `ledger.Ledger.append` | 42 | `self._db.execute("COMMIT")` | `self._db.execute("commit")` | SQL statement text changed only in letter case (BEGIN/SELECT/INSERT/COMMIT/ROLLBACK are case-insensitive) |
| `ledger.Ledger.append` | 45 | `self._db.execute("ROLLBACK")` | `self._db.execute("rollback")` | SQL statement text changed only in letter case (BEGIN/SELECT/INSERT/COMMIT/ROLLBACK are case-insensitive) |
| `decision_gate.luhn_valid` | 24 | `total += d` | `total -= d` | total -= d only negates the sum; (-s) % 10 == 0 iff s % 10 == 0 |
| `fallback.call_with_fallback` | 22 | `raise AssertionError("unreachable: providers is non-empty")` | `raise AssertionError(None)` | AssertionError after a loop that always returns for non-empty providers: unreachable |
| `fallback.call_with_fallback` | 23 | `raise AssertionError("unreachable: providers is non-empty")` | `raise AssertionError("XXunreachable: providers is non-emptyXX")` | AssertionError after a loop that always returns for non-empty providers: unreachable |
| `fallback.call_with_fallback` | 24 | `raise AssertionError("unreachable: providers is non-empty")` | `raise AssertionError("UNREACHABLE: PROVIDERS IS NON-EMPTY")` | AssertionError after a loop that always returns for non-empty providers: unreachable |
| `retrieval.bm25_rank` | 10 | `avg_len = sum(len(t) for t in toks.values()) / len(docs) or 1.0` | `avg_len = sum(len(t) for t in toks.values()) / len(docs) or 2.0` | fallback avg_len only used when every doc is empty; then no query term can match, so avg_len is never read |
| `retrieval.bm25_rank` | 43 | `score += idf * tf[term] * (k1 + 1) / norm` | `score += idf * tf[term] / (k1 + 1) / norm` | (k1+1) -> /(k1+1) or (k1+2) rescales every score by the same positive constant; the function returns order only (and only for k1 > -1, where scores stay positive) |
| `retrieval.bm25_rank` | 46 | `score += idf * tf[term] * (k1 + 1) / norm` | `score += idf * tf[term] * (k1 + 2) / norm` | (k1+1) -> /(k1+1) or (k1+2) rescales every score by the same positive constant; the function returns order only (and only for k1 > -1, where scores stay positive) |
| `retrieval.embed` | 11 | `vec[int.from_bytes(hashlib.sha256(tok.encode()).digest()[:4], "big") % DIM] += 1.0` | `vec[int.from_bytes(hashlib.sha256(tok.encode()).digest()[:4], ) % DIM] += 1.0` | int.from_bytes byteorder defaults to 'big' on Python >= 3.11 (project requires >= 3.12) |
| `retrieval.embed` | 16 | `vec[int.from_bytes(hashlib.sha256(tok.encode()).digest()[:4], "big") % DIM] += 1.0` | `vec[int.from_bytes(hashlib.sha256(tok.encode()).digest()[:4], "big") % DIM] += 2.0` | += 2.0 doubles every component before L2 normalisation; normalised vector is identical (2c/2n == c/n exactly for these counts) |
| `retrieval.vector_rank` | 9 | `sims = {d.id: sum(a * b for a, b in zip(q, embed(d.text), strict=True)) for d in docs}` | `sims = {d.id: sum(a * b for a, b in zip(q, embed(d.text), strict=None)) for d in docs}` | both vectors are always DIM long, so zip strictness is unobservable |
| `retrieval.vector_rank` | 12 | `sims = {d.id: sum(a * b for a, b in zip(q, embed(d.text), strict=True)) for d in docs}` | `sims = {d.id: sum(a * b for a, b in zip(q, embed(d.text), )) for d in docs}` | both vectors are always DIM long, so zip strictness is unobservable |
| `retrieval.vector_rank` | 14 | `sims = {d.id: sum(a * b for a, b in zip(q, embed(d.text), strict=True)) for d in docs}` | `sims = {d.id: sum(a * b for a, b in zip(q, embed(d.text), strict=False)) for d in docs}` | both vectors are always DIM long, so zip strictness is unobservable |

Re-run with **Actions → mutation-score → Run workflow**; the job uploads the counts, every
result and the diff of each survivor.
