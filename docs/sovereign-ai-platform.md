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
- On malformed JSON the extractor makes one repair attempt (fixed 2026-12-13; before that it did not retry). If the repair is also malformed, the call counts as an AI failure, the fields come back empty, the floors escalate the document to review, and a person keys it.
- **Line-item completeness (partial, 2026-12-13).** A template can declare how to recognise a line-item row on the page. If the OCR text shows more rows than the model returned, the band is raised to at least amber. It can only escalate, on both code paths. It works only for templates that declare a row pattern, and only the synthetic evaluation template has one so far.

## 5. Few-shot learning from reviewer corrections

When a reviewer corrects a field on the verification desk, the correction becomes a retrievable example:

1. **Write.** A background queue and worker store the corrected value, its context and an embedding (`all-MiniLM-L6-v2`, 384 dimensions, served by the OCR sidecar) in PostgreSQL with pgvector. Writing in the background keeps the store from being cancelled when the reviewer's request ends.
2. **Retrieve.** On the next extraction for that template, the **three nearest corrections per field** (cosine distance) are retrieved. They are scoped to the template, and each template opts in separately.
3. **Inject.** They go into the prompt's few-shot section as pairs showing what was extracted before and what the reviewer corrected it to.

The loop is verified end to end: after a correction was stored, the next extraction's prompt included it.

**Measured (2026-12-14, synthetic).** The 60-document benchmark was run twice with few-shot off and twice with it on. The 11 examples were reviewer-style corrections to wrong header fields, taken from a separate synthetic batch (26 documents, a different seed, with four colliding note numbers removed) and stored the way production stores them. The median prompt grew from about 1,730 to about 1,990 tokens, which shows the examples were injected.

| | Fully correct (two runs) | Documents with a silent error (two runs) | Date correct, of 60 | Order number correct, of 60 |
|---|---|---|---|---|
| Off | 61.7%, 63.3% | 7, 6 | 57, 57 | 46, 46 |
| On | 65.0%, 61.7% | 4, 7 | 60, 60 | 49, 49 |

At document level the difference is within run-to-run noise, so no document-level gain is claimed. The two fields the corrections targeted improved in both runs with examples. See the [limitations](#11-known-limitations-and-next-steps).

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
- **The vector cut-off.** A fixed cosine-distance cut-off drops weak neighbours, so a query with no good match returns nothing from the vector branch instead of its least-bad chunks. It was checked against a synthetic retrieval evaluation (see limitations), not against real queries. The check kept the cut-off: recall did not change between the cut-off and no cut-off. It also showed that the cut-off does not make the system abstain. For questions with no answer in the corpus, the hybrid query still returned rows (5 of 5 development questions), because distances for relevant and irrelevant chunks overlap.
- **Citations.** The agent's search tool returns chunks with document IDs and is instructed to cite them. Since 2026-12-13 code checks every cited document ID after the reply: an ID must have appeared in a tool result or in what the user supplied in that turn, and a citation that did not is removed or flagged, including citations formatted to slip past a simple text match. The check is deny-by-default and has not been measured on real queries.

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

**Redaction and guardrails (added December 2026).** Two further stages sit in the gateway:
- **Redaction.** For calls that may leave the box, recognised personal data is replaced with request-unique placeholders before the call. The provider and the stored call content see placeholders only. The reply is restored to the original values on the box, and a schema-repair call is built from the text the provider already saw, so originals are never sent off the box by the repair path. A residue check runs over the whole request. In enforce mode a redaction failure refuses the call; in audit mode the redacted text is sent and the failure is recorded. Audit is the appliance default. The most restricted tier never reaches the redaction service and never leaves the box.
- **Guardrails.** Input has invisible and control characters stripped before redaction. Output is checked against the declared schema and gets one repair as a new, separately costed call; a second failure is a typed error, which workflows do not retry.

Which recognisers run is a policy decision, because masking has an accuracy cost (see [limitations](#11-known-limitations-and-next-steps)). On the appliance a narrower, owner-approved set of recognisers runs, aimed at personal identifiers; it was narrowed because the broad set masked business identifiers. Names of people are still masked. Since 2026-12-14 the name recogniser is filtered for precision on business documents: it no longer masks document vocabulary, part numbers or text that runs across layout columns, and a name found once is masked everywhere it recurs in the request.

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

### Fixed since first publication

| Date | Item | Measured effect |
|---|---|---|
| 2026-12-13 | **No idempotency key on document writes into the vault.** A key derived from the content hash and the ID of the hand-off from capture now makes a retried write return the existing document | An integration test on a throwaway database passed 7 of 7, including concurrent identical requests producing one document. With the key logic deliberately broken (two mutations), 5 of the 7 failed, as expected |
| 2026-12-13 (policy improved 2026-12-14) | **The OCR retry path was built but switched off.** Retry with backoff and dead-lettering are live, with a written runbook | In a live drill an OCR outage caused 3 failed dispatches and all recovered on retry; a manual re-queue following the runbook was picked up 16 s after the operator action. A corrupt, unsupported or encrypted PDF is now dead-lettered on the first attempt (12 s after the drop), only when its bytes are unchanged and a second parse confirms the fault; disk-full and file-locked errors stay retryable. Before that change a corrupt PDF used 5 attempts |
| 2026-12-13 | **Citations were not checked by code** | Not measured on real queries. Every cited document ID is now verified against what the turn retrieved; unverified citations are removed or flagged |
| 2026-12-13 | **No gateway-level input and output checks, and no repair on malformed JSON in capture.** Input stripping, an output schema check and one repair now exist in the gateway; capture's direct path gets one repair too | The gateway test namespace passed 1,159 of 1,159 against a throwaway database; the capture extraction tests passed 1,011 with 1 skipped. Content classifiers are not built (see below) |
| 2026-12-13 | **The fail-open defect was found by the benchmark, not by an alert.** Alerts now fire on a green document with zero AI-sourced fields and on an AI failure on a green document, and each band records its reason | Alert delivery was proven with a test alert (accepted, and a task created for each administrator group); the monitoring tests passed 465 of 465. The forced AI-outage drill was written but has not been run (see below) |
| 2026-12-14 | **Redaction was imprecise on business documents, and every capture call was recorded as incomplete.** The name recogniser now ignores document vocabulary, part numbers and text across layout columns; a name found once is masked everywhere in the request; tool arguments are checked after decoding | Every capture call in two 60-document synthetic runs passed the redaction check (194 of 194; previously none did). On 86 synthetic documents, masked name spans fell from 116 to 38, and 48 of 89 labelled names were masked against 45 before, with none lost. The two repeatable release-gate errors caused by masking are gone; what still fails is listed below |
| 2026-12-13 | **A plain build of the OCR image was incomplete.** The English recognition model is now checksum-verified in the build and the embedding model is baked in and warmed at start | The first embedding call 25 s after a cold start took 0.12 s (it had taken 8–12 s, past the client's timeout). The sidecar test suite passed 60 of 60 inside the built image |

### Still limitations

| Limitation | Why it matters | Next step |
|---|---|---|
| **Live confidence is not calibrated.** In the 0.95–0.99 confidence bin, observed accuracy was only 22 of 35 fields (63%) | Some wrong values score high and can auto-approve | An offline isotonic calibration, fitted on a train split of the synthetic benchmark and scored on a held-out split, cut expected calibration error from 0.093 to 0.027; 5-fold grouped cross-validation gave about 0.135 to 0.085. Replayed at the live thresholds and scored only on documents the calibrator was not fitted on, across two runs of 60 documents, silent errors fell from 6 to 4 and auto-approved (green) documents from 90 to 72–74 of 120. Header fields only, synthetic data, not deployed |
| **Few-shot has no demonstrated document-level gain** | The loop works and moved the two targeted fields (date 57 to 60 of 60, order number 46 to 49 of 60, in both runs with examples), but fully correct documents stayed within noise | A larger correction set and more repeats |
| **Retrieval quality is measured only on synthetic data, and the cut-off does not abstain** | On a 63-document synthetic corpus, hybrid retrieval found the right document in the top 5 for 84 of 91 questions (0.923, 95% CI 0.850–0.962; MRR 0.715) against 82 of 91 (MRR 0.662) for vector-only. There is no figure on real queries, and no abstention signal | Label a sample of real queries; find a signal that separates answerable from unanswerable questions |
| **Sovereignty runs in audit mode by default** | Middle-tier data can reach the cloud with only a would-block record; only the most restricted tier is hard-blocked | The enforce-mode decision is open. Capture calls now pass the redaction check, so enforce mode would no longer refuse them on the benchmark documents |
| **Redaction still costs some accuracy, and the name model misses names** | With the default recogniser set, one 60-document synthetic run fell to 32% fully correct: three recognisers built for identity numbers, licence numbers and dates fired 2,069, 695 and 860 times, mostly on SKUs, serials, order and account numbers and dates. The appliance's narrower policy gave 61.7% and 63.3%, with two repeatable auto-approved header errors, and every capture call was recorded as "redaction incomplete". The precision fix of 2026-12-14 (above) removed the two repeatable errors and the incomplete-redaction records. In two further runs fully correct was 65.0% and 61.7% against 65% unredacted, silent-error documents were 7 and 5 against 7, and every capture call passed the redaction check. The release gate still fails both runs: one by a new header error in a prompt where nothing was masked (read correctly in the other run), the other by two documents, where three customer names containing a masked place name came back empty and went to review rather than auto-approval. The name model masks only 48 of 89 labelled South African names in a synthetic test set, and it sometimes masks a place name as a person's name | Tell the model to keep placeholder tokens as written; evaluate a stronger name model; add identical redacted runs: the gate now judges redacted runs against a redacted baseline (2026-12-14), but its noise floor comes from one pair of runs |
| **No content classifiers in the gateway** | Input and output checks are structural (characters, schema). Nothing classifies the meaning of a prompt or reply | Build a content-classifier stage (designed, not built) |
| **The completeness floor covers line items only where a template declares a row pattern** | A document with a missing line item can still be green on a template without one. Offline on stored synthetic results it caught 9 of 18 short line-item results with no false ambers, but the pattern was chosen on the same data. In live runs line-item-only silent errors went from 4 to 2 and 1 (3 and 2 after the precision fix), within noise | Declare row patterns on real templates and measure on a held-out set |
| **No automatic cloud-to-local failover** | During a provider outage, cloud-routed extraction fails and is escalated for review | Deliberate for now, given the local accuracy gap |
| **Monitoring is tasks only, and the forced-failure drill has not run** | Alerts appear as tasks for administrators and as log events; the appliance has no paging or log aggregation | Add a delivery channel; run the drill |
| **The release gate is not in CI** | The extraction benchmark is a required pre-release check with a measured noise floor, but it is run by hand. Offline-test workflows exist for the platform and screening repositories but have not yet been run on the hosting service or made required checks | Run it on a schedule and before tagged releases; require the offline checks on merge |
