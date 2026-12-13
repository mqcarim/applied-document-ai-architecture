# Sovereign AI document and workflow platform

*Sole architect and developer. Status: running on an on-premises appliance in internal use; no end-customer deployments (December 2026). This document covers architecture only; there is no source code in this repository.*

## Contents
1. [Problem and constraints](#1-problem-and-constraints)
2. [Architecture overview](#2-architecture-overview)
3. [The capture pipeline](#3-the-capture-pipeline)
4. [OCR-grounded confidence and fail-closed routing](#4-ocr-grounded-confidence-and-fail-closed-routing)
5. [Few-shot learning from reviewer corrections](#5-few-shot-learning-from-reviewer-corrections)
6. [Permission-aware hybrid RAG](#6-permission-aware-hybrid-rag)
7. [The LLM gateway](#7-the-llm-gateway)
8. [Schema-constrained agent steps](#8-schema-constrained-agent-steps)
9. [CPU-only deployment](#9-cpu-only-deployment)
10. [Trade-offs I made](#10-trade-offs-i-made)
11. [Known limitations and next steps](#11-known-limitations-and-next-steps)

---

## 1. Problem and constraints

Small and mid-sized businesses still run on paper: delivery notes, invoices, signed forms. They want the benefits of LLM extraction and search, but four constraints shape the design:

- **Data control.** Business documents fall under privacy law (POPIA in South Africa). The owner must decide which data may reach a cloud model, and some data must never leave the premises.
- **Hardware.** The appliance runs on a commodity CPU machine. There is no GPU.
- **Mistakes are expensive.** A wrong value that is approved automatically costs more than a document a person has to key. The system has to know when it is unsure, and say so.
- **Fit.** The system must sit beside existing workflows and permissions, not replace them.

## 2. Architecture overview

→ Diagram: [platform-architecture.md](../diagrams/platform-architecture.md)

The appliance is a Docker Compose stack that defines **16 services**. Two of them are optional profiles, so a standard appliance runs fewer. They fall into four layers:

| Layer | Responsibility |
|---|---|
| **Edge** | Reverse proxy with rate limiting; outbound-only tunnel for remote access, so no inbound ports are opened |
| **Applications** | Portal (.NET 8: workflow engine, AI agents, retrieval, the LLM gateway, document vaults); capture service (.NET 8); forms; BI dashboards |
| **AI runtime** | Python OCR sidecar (OCR, born-digital PDF text, embeddings for the few-shot store); two local model runtimes (Ollama) for on-box chat, embeddings and extraction |
| **Data** | PostgreSQL with pgvector for documents, vectors, full-text search, workflow state, and the audit and credit ledgers; Redis |

Design points:
- **One database.** Relational data, vectors, full-text indexes and audit chains all live in PostgreSQL. There is no second store to secure or keep in sync (see [trade-off 10.2](#102-pgvector-inside-postgresql-vs-a-separate-vector-database)).
- **One door to the models.**
  - Chat and embedding calls from the portal and its background services go through the gateway ([section 7](#7-the-llm-gateway)). A speech-to-text path calls its transcription service directly and is not covered by the gateway's controls.
  - The capture service can send its extraction calls through the same gateway or call providers directly; the gateway route is a configuration switch, and the benchmark was run both ways ([extraction benchmark](../benchmarks/extraction-benchmark.md)).
  - The OCR sidecar's own models (OCR, few-shot embeddings) run locally, outside the gateway.
- **Bounded resources.** Every service has a memory limit. The two local model runtimes are pinned to separate CPU core sets and sit on an isolated internal network that only the services that need them can reach.
- **Updates.** The appliance pulls signed release directives and verifies them before applying anything, and it refuses downgrades and replays.

## 3. The capture pipeline

→ Diagram: [capture-pipeline.md](../diagrams/capture-pipeline.md)

**Intake**
- Watched folders (file-system events plus a periodic sweep) and browser upload.
- Files are de-duplicated by content hash, so a replayed file is not processed twice.

**Splitting**
- Multi-document scans are split on separator barcodes, and named barcodes fill index fields directly.

**Reading**
- Scanned pages go to an OCR sidecar running RapidOCR (PP-OCR models on ONNX, CPU only).
- Born-digital PDFs use their text layer instead.
- The sidecar's default recogniser dropped the spaces between words. Switching to the English recogniser raised the share of multi-word values found verbatim from **12.2% to 87.8%**, and cut character error rate from **10.9% to 5.1%** ([benchmark](../benchmarks/extraction-benchmark.md)).

**Extraction**
- Each document type is a template defined in configuration, not code: its fields, the hints for each field, and which model and provider to use.
- The default path sends OCR text (not page images) to a cloud text model in JSON mode at low temperature. Vision and fully local paths can be chosen per template.
- The prompt is assembled in a fixed order:
  1. instruction
  2. JSON shape
  3. few-shot examples
  4. fields
  5. line-item section
  6. OCR text, last
- Reasoning effort is set from evidence. Reasoning tokens share the output budget, and on long documents they crowded out the answer. Setting effort to *low* took truncated or failed calls from **6–8 per run to 0** and cut cost from **$2.55 to $1.31 per 1,000 documents**.

**Routing**
- Every field gets a confidence score ([section 4](#4-ocr-grounded-confidence-and-fail-closed-routing)), and the document takes the band of its worst field:

| Band | Outcome |
|---|---|
| Green | Auto-approved |
| Amber | Verification desk, where a person confirms or corrects highlighted fields |
| Red | Exception queue |

**Learning**
- Reviewer corrections feed the few-shot store ([section 5](#5-few-shot-learning-from-reviewer-corrections)).

On the 60-document synthetic benchmark:
- **Straight-through rate:** 75% of documents auto-approved (green).
- **Header-field accuracy:** 77% to 100% per field.
- **Line items:** 93% recall on SKU, quantity and unit.
- **Latency:** about 13–14 s p50 per document, end to end.
- **Cost:** about **$0.00152** per document.

Full results, including silent errors, are in the [extraction benchmark](../benchmarks/extraction-benchmark.md).

## 4. OCR-grounded confidence and fail-closed routing

**The confidence score.** A field's confidence measures whether the extracted value can be found on the page, not how sure the model is. It combines three signals:

| Signal | Weight |
|---|---|
| Best fuzzy match of the value against any OCR line | largest |
| Token overlap between the value and the OCR text | middle |
| Mean OCR engine confidence | smallest |

- **Why the engine's own confidence counts least.** It says how sure the OCR is about the characters, not whether the extracted value is on the page. An earlier version also had a model-probability term; no provider returned usable probabilities, so it was removed and the remaining weights renormalised.
- **Bands.** A green threshold and a lower amber threshold, with defaults set from labelled documents. Templates can override both, and amber can also be overridden per field.

**Fail-closed floors.** After banding, two floors run. Both can only escalate a band, never relax one:

```text
band = worst(field_bands)               # worst of zero fields must NOT be green
if header_extraction_failed:            # model error, empty answer, or header answer cut off
    band = RED
elif any(required_header_field is blank):
    band = max(band, AMBER)             # never auto-approve an incomplete document
if line_item_answer_truncated:
    band = max(band, AMBER)             # a cut-off list is only a prefix of the rows
```

The floors exist because of a real defect, found by the benchmark ([case study](../benchmarks/extraction-benchmark.md#case-study-the-fail-open-defect)):
- When extraction returned nothing, the band was computed from barcode fields alone. It came out green, and the document was auto-approved.
- The fix applies to both code paths that produce bands.
- On malformed JSON the extractor does not retry. The fields come back empty, so the floors escalate the document to review, and a person keys it.

## 5. Few-shot learning from reviewer corrections

When a reviewer corrects a field on the verification desk, the correction becomes a retrievable example:

1. **Write.** A background queue and worker store the corrected value, its context and an embedding (`all-MiniLM-L6-v2`, 384 dimensions, served by the OCR sidecar) in PostgreSQL with pgvector. Writing in the background keeps the store from being cancelled when the reviewer's request ends.
2. **Retrieve.** On the next extraction for that template, the **three nearest corrections per field** (cosine distance) are retrieved. They are scoped to the template, and each template opts in separately.
3. **Inject.** They go into the prompt's few-shot section as pairs showing what was extracted before and what the reviewer corrected it to.

The loop is verified end to end: after a correction was stored, the next extraction's prompt included it. Whether it improves accuracy has not yet been measured ([limitations](#11-known-limitations-and-next-steps)).

## 6. Permission-aware hybrid RAG

Documents in vaults are chunked and embedded with `qwen3-embedding:0.6b` (1,024 dimensions), which runs locally. Chunks are stored in pgvector with HNSW indexes, beside a full-text index.

Retrieval is **one SQL function**, which applies the permission check, both retrieval branches and the score fusion in a single statement:

```text
allowed_vaults  = vaults WHERE acl_allows(vault.groups, caller.groups)   -- computed once
vector_branch   = chunks JOIN allowed_vaults
                  WHERE cosine_distance(chunk, query) <= CUTOFF   -- a fixed distance cut-off
                  RANK BY cosine_distance                                 -- capped
text_branch     = chunks JOIN allowed_vaults
                  WHERE full_text_match(chunk, query)
                  RANK BY text_rank                                       -- capped
score(chunk)    = 1/(60 + vector_rank) + 1/(60 + text_rank)               -- reciprocal rank fusion
```

- **Permissions before ranking.** A chunk the caller cannot see never enters either branch. Nothing is retrieved and then filtered in application code, so ranking cannot reveal that a restricted document exists.
- **One place for permission logic.** The vault access check is a single SQL function, joined into every retrieval branch, so there is one place to audit.
- **Why RRF.** Cosine distances and full-text ranks are on different scales. Fusing ranks with k = 60 avoids tuning a weighted score, and holds up when one branch returns nothing, such as an exact invoice number the embedding model handles badly.
- **The vector cut-off.** A fixed cosine-distance cut-off drops weak neighbours, so a query with no good match returns nothing from the vector branch instead of its least-bad chunks. It was checked against a synthetic retrieval evaluation (see limitations), not against real queries.
- **Citations.** The agent's search tool returns chunks with document IDs and is instructed to cite them. Citations are not yet checked by code.

## 7. The LLM gateway

→ Diagram: [llm-gateway.md](../diagrams/llm-gateway.md)

The gateway is a middleware chain built on **Microsoft.Extensions.AI**. Each middleware is a decorator around a chat client.

**The endpoint loop.** For each configured endpoint, in order, the request runs through the full chain, outermost first:

| # | Middleware | Responsibility |
|---|---|---|
| 1 | **Kill switch** | Refuses calls immediately when an operator stops a model, a feature or everything. Checked before any other work |
| 2 | **Sovereignty gate** | Checks the data-sensitivity tier declared on the request against where this endpoint sends data (see the tier rules below) |
| 3 | **Credits** | Reserves estimated cost before the call and settles actual tokens after it. A depleted balance pauses dependent workflow instances instead of failing them silently |
| 4 | **Provenance** | Records each call (model, tokens, cost, latency, trace ID) in the call ledger |
| 5 | **Resilience** | Retries transient failures with backoff |
| 6 | **Provider adapter** | OpenAI-compatible (Groq), Azure OpenAI or Ollama |

Sovereignty tier rules:
- **Most restricted tier:** can never reach a non-local endpoint, in any mode.
- **Middle tier:** needs a documented legal basis before it may go to a cloud region.
- **Modes:** enforce mode blocks middle-tier violations; audit mode records them and lets the call proceed. The mode is configuration, and enforcement of the middle tier is not yet the default (see limitations). The most restricted tier is blocked in both modes.
- **A block is final for that call.** The gateway does not try the next endpoint after a sovereignty block. So a feature that may carry the most restricted tier must be routed to a local endpoint first; routed to a cloud endpoint first, its calls are refused, not rerouted. Routing order is therefore part of the safety configuration, and a misrouted feature fails closed.

**Fallback is deliberately narrow.**
- The loop moves to the next endpoint only when the provider itself failed.
- It never falls back after a refusal, a kill-switch hit, a sovereignty block or a call the credit check refused. Falling back in those cases would route around the control that stopped the call.

**Model retirement is configuration.** When a provider withdrew the original extraction model, every call started failing. Because model IDs are configuration rather than code, recovery was a one-line pin to a new model, followed by a re-run of the benchmark to confirm accuracy.

## 8. Schema-constrained agent steps

The workflow engine has an **agent step**: it invokes a configured agent and maps the result into workflow variables. The workflow author can constrain each step:

- **Schema.** A JSON Schema (draft 2020-12) that the response must satisfy.
- **Repair.** On a schema or rationale failure, the step makes one repair attempt that feeds the model the specific validation error, then fails the step. This is on by default.
- **Verification mode.** Opt-in. It sets temperature to 0, unless the author explicitly overrides it, and requires a non-empty rationale field, so a verdict is never returned without its reasoning.
- **Test mode.** Returns without calling the model, so workflow logic can be tested in isolation.

The portal also has a **tool-calling assistant**:
- **Bounded.** At most **five tool rounds** per turn, under a per-turn wall-clock budget.
- **Tools.** Knowledge search, document lookup, task creation, workflow start and status, document drafting and notifications.
- **Access and validation.** Each tool is gated by the user's group membership, and its parameters are validated before execution.

## 9. CPU-only deployment

There is no GPU tier. Local inference runs on CPU, and these steps make that workable:

- **Two local runtimes on separate core sets.** Batch extraction and graph building cannot starve interactive chat and embeddings.
- **Thread count tuned.** With default threading, a 4-billion-parameter Gemma 3 model managed **0.05 tokens/s**. Pinned to an explicit thread count, the same model ran at **11.66 tokens/s**.
- **Models stay loaded.** Interactive models are kept resident, and memory limits are sized to the models actually loaded.

**What CPU-only costs.** On the same 12 synthetic documents, a 7-billion-parameter local model got **51.4%** of header fields right, against **88.9%** for the cloud pipeline, and took about **208 s** per document ([details](../benchmarks/extraction-benchmark.md#on-box-comparison)).

Local inference is therefore a **sovereignty option** chosen per template for data that must not leave the box. It is not a cost saving, and it is not an outage fallback.

---

## 10. Trade-offs I made

### 10.1 CPU-only appliance vs GPUs
- **Decision.** Commodity CPU hardware. Cloud models are the default, behind the LLM gateway, and local models are an option per template.
- **Alternatives considered.** A GPU appliance, or GPU cloud hosting for open-weight models.
- **Why.**
  - A GPU makes the appliance far more expensive and power-hungry for a small business.
  - The measured quality gap of a small local model (above) is about model size as much as speed. My judgment is that a GPU would mainly buy latency, not accuracy.
  - Sending data to the cloud safely is a matter of policy, which the gateway checks per request.
- **Cost.** The most restricted data gets lower quality and slow processing. The rest of the system depends on a cloud provider being available.
- **Revisit when.** Small open-weight models close the quality gap on CPU, or a customer's data policy forbids cloud processing entirely.

### 10.2 pgvector inside PostgreSQL vs a separate vector database
- **Decision.** Vectors, full-text search, permissions and documents all live in one PostgreSQL database.
- **Alternatives considered.** A dedicated vector database alongside the relational store.
- **Why.**
  - Permission filtering happens before ranking, in the same statement as retrieval.
  - There is one backup and restore, one system to secure and patch, and no sync job that can fall behind.
  - My judgment is that HNSW in pgvector suits appliance-scale corpora. That has not been load-tested.
- **Cost.** Fewer tuning knobs and less horizontal scale than a dedicated engine. Re-indexing competes with transactional load.
- **Revisit when.** A deployment holds an order of magnitude more chunks than an appliance does, or needs multi-tenant shared retrieval.

### 10.3 OCR-grounded confidence vs model self-confidence
- **Decision.** Confidence measures whether the value is on the page, not how sure the model is.
- **Alternatives considered.** Model-reported confidence, or token log-probabilities.
- **Why.**
  - The providers used returned no usable probabilities.
  - Self-reported confidence from an LLM is not trustworthy.
  - Grounding against the OCR text is cheap, deterministic and explainable to a reviewer: *"this value does not appear on the page"*.
- **Cost.** It is a heuristic, and it is not calibrated (see limitations). A value can appear on the page and still be the wrong field, for example an order number read as an account number.
- **Mitigation.** Worst-field banding, the fail-closed floors, and thresholds set from benchmark replays.
- **Revisit when.** Providers return reliable token probabilities, or calibration data is large enough to fit per-template calibrators.

### 10.4 Single-shot RAG vs a multi-agent investigator
- **Decision.** The investigator does not ship. A LangGraph investigator was built as an experiment and stayed one; the product's question answering is the bounded tool-calling assistant described in [section 8](#8-schema-constrained-agent-steps).
- **Alternatives considered.** The investigator (planner, parallel hypothesis branches, critic, verifier) as the default question-answering path.
- **Evidence.** A pre-registered test on 100 sealed questions over a 63-document synthetic corpus, comparing a purpose-built single-shot RAG harness with the investigator over the same retriever. Neither arm is the shipped assistant; an arm for it was designed and not run:

| System | Score | Cost per question | Latency p50 |
|---|---|---|---|
| Single-shot RAG | **68%** (95% CI 58–76) | **$0.00049** | **1.5 s** |
| Investigator | **62%** (95% CI 52–71) | **$0.00787**, about 16× | **39 s**, about 26× |

  The difference was not significant: exact McNemar p = 0.31 (15 questions only RAG passed, 9 only the investigator passed). The test cannot show the two are equivalent: the interval on the difference runs to about 4 points in the investigator's favour. [Full write-up](../benchmarks/rag-vs-agent-test.md).
- **Why.** The agent was not shown to be better, and it was much more expensive and slower; the cost decided it.
- **Cost.** Questions that genuinely need several hops get no extra machinery.
- **Revisit when.** A question class shows a significant gain for the agent on a sealed test.

---

## 11. Known limitations and next steps

| Limitation | Why it matters | Next step |
|---|---|---|
| **Confidence is not calibrated.** In the 0.95–0.99 confidence bin, observed accuracy was only 22 of 35 fields (63%) | Some wrong values score high and can auto-approve | An offline isotonic calibration and threshold replay on the synthetic benchmark was built in December 2026; live thresholds are unchanged until it is validated on more data |
| **The few-shot gain has not been measured** | The loop works end to end, but its accuracy benefit is unproven | A/B the benchmark with few-shot off and on, using corrections seeded from a separate synthetic batch |
| **Retrieval quality measured only on synthetic data** | A retrieval evaluation with a vector cut-off calibration was built in December 2026 on a synthetic corpus; there is no figure on real queries | Label a sample of real queries and repeat |
| **Sovereignty runs in audit mode by default** | Middle-tier data can reach the cloud with only a would-block record; only the most restricted tier is hard-blocked | Turn on enforce mode once a redaction stage exists |
| **No PII redaction before cloud calls** | Enforce mode can only refuse, not redact, which limits what can use cloud models | Add a redaction stage before the sovereignty gate |
| **No gateway-level input and output guardrails** | Each feature validates its own outputs | Shared guardrail and schema-repair stages in the gateway |
| **The completeness floor covers header fields; line items only on truncation** | A document with a missing line item can still be green | Extend the floor to line-item completeness |
| **No automatic cloud-to-local failover** | During a provider outage, cloud-routed extraction fails and is escalated for review | Deliberate for now, given the local accuracy gap |
| **The OCR retry path is built but switched off** | Pending a soak test | Enable after soak; document dead-letter handling |
| **No idempotency key on document writes into the vault** | A retried write could duplicate a document | Add an idempotency key |
| **The release gate is not in CI** | Since December 2026 the extraction benchmark is a required pre-release check with a measured noise floor, but it is run by hand, not on every merge | Run it in CI on a schedule and before tagged releases |
| **Monitoring** | The fail-open defect was found by the benchmark, not by an alert | Alert on green documents with zero AI-sourced fields, and on AI failure rate rising while the green rate stays flat |
