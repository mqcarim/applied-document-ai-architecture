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

## Are the tests meaningful?

`scripts/mutation_check.py` breaks the implementation six ways in a temporary copy: the
worst band of an empty set becomes green, fallback continues after a policy block, the ACL
filter is skipped, the timestamp or the previous hash is dropped from the row hash, and the
legibility floor is dropped. It fails unless the unmutated suite passes and every break turns
it red. CI runs it on every push.

## Honest limits

- The ledger is tamper-evident, not tamper-proof: without an externally anchored head hash,
  tail truncation or a full rewrite is undetectable.
- The vector branch is a hashed bag of words standing in for a real embedding model.
- The Luhn checksum is a synthetic stand-in for a real identity-number checksum.
