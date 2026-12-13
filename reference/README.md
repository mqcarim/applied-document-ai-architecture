# docai-patterns: reference implementations

Five small, runnable sketches of patterns described in the write-ups in this repository.
They were written from scratch for this repository from the public write-ups. They are not
code from the systems described, and they are illustrative, not production. All example
data is synthetic.

| Pattern | Module | Tests | Write-up section |
|---|---|---|---|
| Hash-chained audit ledger (tamper-evident) | [`ledger.py`](src/docai_patterns/ledger.py) | [`test_ledger.py`](tests/test_ledger.py) | [Agentic screening, section 9](../docs/agentic-screening-service.md#9-the-hash-chained-audit-ledger) |
| Fail-closed worst-field banding | [`banding.py`](src/docai_patterns/banding.py) | [`test_banding.py`](tests/test_banding.py) | [Platform, section 4](../docs/sovereign-ai-platform.md#4-ocr-grounded-confidence-and-fail-closed-routing), [case study](../benchmarks/extraction-benchmark.md#case-study-the-fail-open-defect) |
| Narrow provider fallback | [`fallback.py`](src/docai_patterns/fallback.py) | [`test_fallback.py`](tests/test_fallback.py) | [Platform, section 7](../docs/sovereign-ai-platform.md#7-the-llm-gateway) |
| ACL-before-rank hybrid retrieval, RRF | [`retrieval.py`](src/docai_patterns/retrieval.py) | [`test_retrieval.py`](tests/test_retrieval.py) | [Platform, section 6](../docs/sovereign-ai-platform.md#6-permission-aware-hybrid-rag) |
| Deterministic decision gate | [`decision_gate.py`](src/docai_patterns/decision_gate.py) | [`test_decision_gate.py`](tests/test_decision_gate.py) | [Agentic screening, section 7](../docs/agentic-screening-service.md#7-the-deterministic-decision-gate) |

## Quickstart

```bash
# uv
uv sync --extra dev
uv run pytest
uv run docai-ledger demo demo.db && uv run docai-ledger verify demo.db

# pip
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

## Behaviour worth knowing

- **Ledger.** `append` reads the last row and inserts inside one `BEGIN IMMEDIATE`
  transaction, and `seq` is the primary key, so two writers cannot fork the chain.
  `docai-ledger verify` opens the file read-only. It never creates a file or table. A
  missing file or table prints `ERROR: ...` and exits 2. A ledger with zero rows prints
  `EMPTY: 0 rows` and exits 1; pass `--allow-empty` to accept it (exit 0). A broken chain
  exits 1 with the first bad `seq`.
- **Banding.** The document band is the worst field band, and no fields is RED. A failed
  extractor is RED and the reason is kept (`extractor raised TimeoutError`).
  `assess_extraction` returns the band and a tuple of reasons. If you pass `required_fields`,
  any that is absent or has a score of `None` (read, but empty) floors the document at AMBER
  with the reason `required field empty: <name>`, even when every other field is green.
  `incomplete` and `truncated_list` can still be passed by the caller.
- **Fallback.** A returned `ProviderError`, or a raised `TimeoutError` or `ConnectionError`,
  moves to the next provider. A refusal, a policy block, or a poor answer (`Ok` with
  whatever content) is returned at once. Other exceptions propagate.
- **Decision gate.** Precedence, highest first: INVESTIGATE, NEEDS_REVIEW, NOT_RECOMMENDED,
  CONSIDER, PROCEED. Only claims with `material=True` count toward the review ratio.

## Are the tests meaningful?

`scripts/mutation_check.py` applies 22 hand-written breaks, one at a time, to a temporary
copy of the package (the copy's `src` is put first on `PYTHONPATH`, so the mutated code is
what runs). It fails unless the unmutated suite passes and every break makes pytest fail.
The breaks cover: empty-set worst band, fallback after a policy block, a raised timeout not
falling back, the ACL filter, either retrieval branch removed, `RRF_K = 1`, decision-gate
precedence swaps and ignoring `material`, the legibility floor, the derived `incomplete`
flag, an empty ledger reported OK, the ledger sequence check, each of timestamp, `seq`
and previous hash dropped from the row hash, the `prev_hash` link check removed, `BEGIN
IMMEDIATE` weakened to a deferred `BEGIN`, a connection error not treated as a provider fault,
the ACL needing all of a document's groups instead of any, and BM25 without IDF. The last five
were added after an independent review hand-wrote mutants and those five survived. The list is
hand-written, so it is evidence the listed behaviours are tested, not a general mutation score.
For that, `.github/workflows/mutation-score.yml` runs mutmut over all of `src/` on demand: 609
of 642 mutants killed (94.9%). The 33 survivors are 32 equivalent mutants and one tuning
constant, each listed with its reason in [MUTATION_SURVIVORS.md](MUTATION_SURVIVORS.md).
The hand-written check runs on every push, on every matrix cell, together with
ruff, `mypy --strict` on `src`, and pytest against the installed package.

## Honest limits

- The ledger is tamper-evident, not tamper-proof: without an externally anchored head hash,
  tail truncation or a full rewrite is undetectable.
- The vector branch is a hashed bag of words standing in for a real embedding model.
- The Luhn checksum is a synthetic stand-in for a real identity-number checksum.
- Required-field checking in banding only knows fields you declare; an undeclared field that
  comes back empty is not caught.
