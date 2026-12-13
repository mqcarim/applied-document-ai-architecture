# Applied Document AI: architecture and evaluation

[![reference](https://github.com/mqcarim/applied-document-ai-architecture/actions/workflows/reference.yml/badge.svg)](https://github.com/mqcarim/applied-document-ai-architecture/actions/workflows/reference.yml)

**Qasim Carim** · AI Solutions Architect & Applied AI Engineer · Johannesburg · [LinkedIn](https://www.linkedin.com/in/qasimcarim)

Two document-AI systems I designed and built alone, explained at architecture level: what they do,
the decisions behind them, how each decision was measured, and where they still fall short. The
patterns that carry the safety argument are also implemented here as a small, tested Python
package you can run in a minute.

## The systems

| | Sovereign document and workflow platform | Agentic document screening service |
|---|---|---|
| What | On-premises appliance: capture, OCR, LLM extraction, permission-aware RAG, workflows. 16 containerised services on commodity CPU hardware | Checks a submission pack's documents against what the submitter declared. Fixed 12-node LangGraph pipeline, four model-backed agents, deterministic decision gate |
| Status | Running on an appliance in internal use; no end-customer deployments | Live (December 2026) |
| Volume | Not published | 100 real submissions replayed dry-run with 0 errors; a live batch of 25 written back with 0 held; audit chain verified across 17,964 events |
| My role | Sole architect and developer | Sole architect and developer |
| Write-up | [Platform](docs/sovereign-ai-platform.md) | [Screening service](docs/agentic-screening-service.md) |

## Key results

| Result | Basis | Detail |
|---|---|---|
| Fully correct documents **48% → 65%** after changes the benchmark drove | 60 synthetic documents, run twice | [Extraction benchmark](benchmarks/extraction-benchmark.md) |
| A **fail-open defect** found the day the benchmark first ran: empty extractions were auto-approved. Fixed to escalate | Same set | [Case study](benchmarks/extraction-benchmark.md#case-study-the-fail-open-defect) |
| **0/20** false contradictions on honest packs (95% CI 0.0–16.1%), pinned by a release gate | Held-out synthetic packs | [Release gate](benchmarks/release-gate.md) |
| A multi-agent investigator was **no better** than single-shot RAG (62/100 vs 68/100, McNemar p = 0.31) at ~16× the cost. RAG shipped | Pre-registered, sealed synthetic questions | [RAG vs agent](benchmarks/rag-vs-agent-test.md) |
| No cheaper or local reading stack met the pre-registered rule to replace cloud vision | 280 synthetic documents; real packs for agreement only | [Reading-path study](benchmarks/reading-path-study.md) |

## Decision records

| # | Context | Decision | Evidence | Consequence |
|---|---|---|---|---|
| 1 | A screening outcome must be explainable, repeatable and fair to the submitter | Code decides from a claim matrix; the LLM assessment is advisory and never read by the gate | The assessor separated real outcomes with AUC **0.57** (95% CI 0.45–0.68) on 98 submissions | Outcomes are auditable and testable; no model output can choose one ([12.1](docs/agentic-screening-service.md#121-deterministic-decision-gate-vs-llm-judgment)) |
| 2 | A false accusation is the worst error the screening service can make | Contradiction needs legible evidence; an identity contradiction needs three concordant checksum-valid reads | **0/20** false contradictions on honest packs | Recall is traded for safety: **15/20** planted discrepancies contradicted, the other 5 "could not check" ([12.2](docs/agentic-screening-service.md#122-recall-vs-false-contradictions)) |
| 3 | Question answering over documents, where agents were the obvious candidate | Single-shot RAG is the default; agents are opt-in where they show measured value | Pre-registered sealed test: no significant gain, ~16× cost, ~26× p50 latency | The simple design shipped; the agent stayed experimental ([10.4](docs/sovereign-ai-platform.md#104-single-shot-rag-vs-a-multi-agent-investigator)) |
| 4 | Small and mid-size owners cannot run GPUs; some data must never leave the box | CPU-only appliance; cloud models behind a sovereignty gate; local models only where data must stay on the machine | A 7B local model got **51.4%** of header fields vs **88.9%** for cloud, at ~208 s per document (12 synthetic documents) | Local inference is a sovereignty option, not a cost saving or an outage fallback ([10.1](docs/sovereign-ai-platform.md#101-cpu-only-appliance-vs-gpus)) |
| 5 | Retrieval must never surface a document the caller may not read | Permissions, vectors and full-text in one PostgreSQL query; the ACL filters before either branch ranks; RRF with k = 60 | Property-tested in the [reference package](reference/) and in [grounded-qa-lab](https://github.com/mqcarim/grounded-qa-lab), where filtering only citations still leaked 64/400 answers and in-query filtering leaked none | One store to secure and back up; a dedicated vector database's scale features are given up ([10.2](docs/sovereign-ai-platform.md#102-pgvector-inside-postgresql-vs-a-separate-vector-database)) |

## Reading-path study: the numbers

Synthetic documents with known truth. Correct answers as k/n with 95% Wilson intervals. Local
vision ran on a 100-document subset.

| Stack | Identity documents | Qualifications | Supporting documents | Honest packs wrongly flagged |
|---|---|---|---|---|
| Cloud vision (reference) | 526/600 = 87.7% (84.8–90.1) | 80/80 = 100% (95.4–100) | 140/140 = 100% (97.3–100) | 0/40 |
| OCR + cloud text model | 422/600 = 70.3% (66.6–73.9) | 80/80 = 100% (95.4–100) | 140/140 = 100% (97.3–100) | 0/40 |
| OCR + local text model | 445/600 = 74.2% (70.5–77.5) | 80/80 = 100% (95.4–100) | 46/140 = 32.9% (25.6–41.0) | 0/40 |
| Local vision model | 148/180 = 82.2% (76.0–87.1) | 40/40 = 100% (91.2–100) | 4/69 = 5.8% (2.3–14.0) | 0/10 |

The local stacks read supporting-document content correctly (140/140 and 69/69) but wrote dates
in a format the pipeline rejects; a shared date normaliser could recover that and is not built.
Method, the replacement rule and limitations are in the [study](benchmarks/reading-path-study.md).

## Runnable reference implementation

[`reference/`](reference/) is a small Python package implementing the five patterns the safety
argument rests on. Each module links to the write-up section it illustrates. CI runs it on Ubuntu
and Windows with Python 3.12 and 3.13, and a mutation check breaks each pattern on purpose to prove
the tests notice.

| Pattern | Code | Tests |
|---|---|---|
| Hash-chained, tamper-evident audit ledger with a `verify` CLI | [ledger.py](reference/src/docai_patterns/ledger.py) | [tests](reference/tests/test_ledger.py) |
| Fail-closed worst-field banding, with the fail-open regression test | [banding.py](reference/src/docai_patterns/banding.py) | [tests](reference/tests/test_banding.py) |
| Provider fallback on provider errors only, never after a refusal or policy block | [fallback.py](reference/src/docai_patterns/fallback.py) | [tests](reference/tests/test_fallback.py) |
| ACL-before-rank hybrid retrieval with RRF (k = 60) | [retrieval.py](reference/src/docai_patterns/retrieval.py) | [tests](reference/tests/test_retrieval.py) |
| Deterministic decision gate over a claim matrix, with the legibility rule | [decision_gate.py](reference/src/docai_patterns/decision_gate.py) | [tests](reference/tests/test_decision_gate.py) |

```sh
cd reference && uv sync --extra dev && uv run pytest     # or: pip install -e ".[dev]" && pytest
```

## Repository map

```text
docs/         the two architecture write-ups (pipeline, guard, claim matrix, gateway, RAG, ledger)
diagrams/     platform, capture pipeline, LLM gateway, screening pipeline (Mermaid)
benchmarks/   extraction benchmark and postmortem, reading-path study, RAG vs agent, release gate
reference/    runnable reference implementation of five patterns, with tests and CI
```

## Engineering principles

- **Measure before you scale.** The riskiest decisions (how to read documents, whether to use
  agents, what may auto-approve) were settled on fixed datasets, and negative results are
  published as they came out.
- **Fail closed.** No answer, malformed output or a truncated answer never produces an approval.
  A floor can only escalate a band.
- **Code decides.** Models read, extract and propose; deterministic code makes the decision.
- **Sovereignty is enforced, not documented.** Sensitivity is declared on each model request and
  checked in the gateway; the most restricted class cannot reach a cloud model in any mode.

## How this was built

I designed both systems, built them, ran them and made every decision recorded here. The
write-ups were drafted with Claude Code (Anthropic's coding agent) from my repositories and notes,
under my direction. Claude Code also wrote the `reference/` package,
working only from the public write-ups in this repository, with no access to the private code;
its tests are mutation-checked in CI. Every figure was checked against a private evidence file
that records the source of each number. Reviews mentioned in the history were run by separate
Claude instances briefed as sceptical reviewers, not by people.

## Scope and confidentiality

- **Here:** architecture-level descriptions, aggregate results, and a reference package written
  for this repository. Pseudocode and reference code are not taken from either codebase.
- **Not here:** source code, prompts, test fixtures, raw benchmark data, real documents, personal
  data, deployment or security configuration.
- **Numbers:** aggregates from the runs described. Synthetic datasets are labelled synthetic;
  real-data figures are agreement or completion rates, never accuracy.

## Licence

Documentation: [CC BY 4.0](LICENSE). Code in `reference/`: [Apache-2.0](reference/LICENSE).
