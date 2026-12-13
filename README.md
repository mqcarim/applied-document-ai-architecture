# Applied Document AI: architecture and evaluation

**Qasim Carim** · AI Solutions Architect & Applied AI Engineer · Johannesburg, South Africa · [LinkedIn](https://www.linkedin.com/in/qasimcarim)

This repository explains two document-AI systems I designed and built: how they work, the trade-offs behind them, how they were measured, and where they still fall short. It holds architecture write-ups, diagrams and benchmark methodology. It does not hold source code, prompts, real documents or personal data, and every benchmark dataset is labelled synthetic where it is.

---

## The two systems

### 1. Sovereign AI document and workflow platform
*Sole architect and developer · Status: running on an on-premises appliance in internal use; no end-customer deployments (December 2026)*

- **What it is.** An on-premises appliance for document capture, LLM extraction, retrieval and document workflows. It runs on commodity CPU hardware and defines 16 containerised services, so business data stays under the owner's control.
- **Extraction.** Every result is grounded in the OCR text. A failed, empty or truncated extraction is escalated to a person instead of being approved.
- **Model access.** Portal model calls go through one gateway, which applies a kill switch, data-sovereignty tiers, per-call credit metering and provider fallback.
- **Retrieval.** Document permissions are enforced inside the database query itself.

→ [Architecture write-up](docs/sovereign-ai-platform.md)

### 2. Agentic document screening service
*Multi-agent system · Status: pilot (December 2026)*

- **What it does.** Checks the documents in a submission pack against what the submitter declared.
- **Agents.** Four model-backed agents with separate roles read the documents, screen for injected instructions, assess the evidence and check that assessment with a model from a different family.
- **Orchestration.** A fixed 12-node LangGraph pipeline runs the agents. The recommendation itself is made by deterministic code, not by a model.
- **Audit and release.** Every model call and decision is written to a hash-chained audit ledger. Before a reader change ships, a scripted gate compares it with a held-out synthetic test split.

→ [Architecture write-up](docs/agentic-screening-service.md)

---

## Key results

| Area | Result | Basis | Write-up |
|---|---|---|---|
| Extraction accuracy | Fully correct documents rose from **48% to 65%** after changes driven by the benchmark | 60 synthetic documents | [Extraction benchmark](benchmarks/extraction-benchmark.md) |
| Extraction safety | The benchmark found a **fail-open defect**: documents were auto-approved when extraction returned nothing. Fixed so failures escalate | Same synthetic set | [Case study](benchmarks/extraction-benchmark.md#case-study-the-fail-open-defect) |
| Screening safety | **0/20 false contradictions** on honest packs, checked by the release gate | Held-out synthetic test split | [Release gate](benchmarks/release-gate.md) |
| Agent vs RAG | A multi-agent investigator showed **no significant gain** over single-shot RAG, at much higher cost and latency. It stayed experimental | Pre-registered, sealed synthetic question set | [RAG vs agent test](benchmarks/rag-vs-agent-test.md) |

Sample sizes, confidence intervals and results that came out negative are in the benchmark write-ups.

---

## Repository map

```text
README.md                          you are here
docs/
  sovereign-ai-platform.md         capture, confidence, RAG, LLM gateway, agent steps, CPU-only deployment
  agentic-screening-service.md     12-node pipeline, injection guard, claim matrix, verifier, decision gate, ledger
diagrams/
  platform-architecture.md         services and data flow
  capture-pipeline.md              intake → OCR → extraction → confidence bands → verification, plus the few-shot loop
  llm-gateway.md                   middleware chain and provider fallback
  screening-pipeline.md            the 12 nodes, guard, verifier and decision gate
benchmarks/
  extraction-benchmark.md          60 synthetic documents; 48% → 65%; fail-open postmortem
  reading-path-study.md            how documents should be read: vision vs OCR + text model
  rag-vs-agent-test.md             pre-registered test: single-shot RAG vs a multi-agent investigator
  release-gate.md                  what blocks a change, and why
LICENSE                            CC BY 4.0 (documentation)
```

**Suggested reading order.**
- **5 minutes:** this page and the [diagrams](diagrams/).
- **20 minutes:** the two architecture write-ups.
- **Methodology:** the [benchmarks](benchmarks/).

---

## Engineering principles

**Measure before you scale.**
- The decisions that carry the most risk (how documents are read, whether to use agents, what may auto-approve) were settled on fixed datasets, and negative results are reported as they came out.
- A pre-registered test found that a multi-agent investigator did no better than single-shot RAG, at about 16× the cost. Single-shot retrieval remained the shipped design ([details](benchmarks/rag-vs-agent-test.md)).
- Where something has not been measured yet, the write-ups say so.

**Fail closed.**
- A model that returns nothing, returns malformed output or runs out of tokens never produces an approval; the document is escalated to a person.
- The fix for routing can only escalate a band, never relax it.

**Deterministic decisions over LLM judgment.**
- Models read documents, extract values and propose findings. Code makes the decision, using rules that can be explained, tested and audited.
- An LLM assessment that measured close to chance on real data stays advisory, by design.

**Sovereignty by design.**
- Data sensitivity is declared on each model request and checked in the gateway, not left to a policy document.
- The most restricted class of data cannot reach a cloud model in any configuration.

---

## Scope and confidentiality

- **What is here:** descriptions of the systems at architecture level. The short pseudocode blocks were written for this repository and are not taken from either codebase.
- **What is not here:** source code, prompts, test fixtures, raw benchmark data, real documents, personal data, and deployment or security configuration.
- **Where the numbers come from:** each figure is an aggregate from the benchmark runs described. Synthetic datasets are labelled synthetic. Real-data figures are labelled as agreement or completion rates, not accuracy.

## Licence

Documentation is licensed under [CC BY 4.0](LICENSE).
