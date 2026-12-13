# RAG vs agent: a pre-registered test

*The corpus and questions are **labelled synthetic data**, run through the real retrieval pipeline and live cloud models. No production data was used.*

**Question.** Does a multi-agent investigator answer document questions better than single-shot retrieval-augmented generation (RAG), enough to justify its cost?

**Answer.** No. On 100 sealed questions, single-shot RAG scored **68%** and the investigator **62%**. The difference was not significant (exact McNemar **p = 0.31**). The investigator cost about **16×** more per question and was about **26×** slower at p50.

**Decision.** Single-shot retrieval stays the shipped design. The investigator stays an experimental component outside the product.

---

## Systems compared

| | Single-shot RAG (control harness) | Multi-agent investigator |
|---|---|---|
| Shape | One hybrid search, then one generation call | LangGraph plan-and-execute graph |
| Steps | Retrieve → answer | Intake → planner → parallel hypothesis branches → join → critic → verifier → human review → finalise |
| Retrieval | Same retrieval service, over MCP | Same retrieval service, over MCP |
| Generation model | gpt-oss-120b | gpt-oss-120b, plus separate models for routing and critique |

Both systems used the **same corpus, the same retriever and the same generation model**. Only the orchestration differed. The control is a purpose-built single-shot harness, not the product's own assistant: arms for the product assistant were designed but not run.

---

## Pre-registration

The pre-registration was committed to version control **before the test split was opened**. It fixed the following:

- **Seal.** The test questions were sealed with a SHA-256 hash. The run checks the seal first and aborts if it is broken.
- **Frozen artefacts.** The hashes of the scorer, the investigator's prompts, the control's prompt, the question loader, the model-routing policy and the agent source code were all recorded. Nothing could change after results were seen.
- **One run per system,** on all 100 test questions. Development used a separate dev split with repeated runs.
- **Primary metric:** a deterministic pass, scored by code. A pass means every required fact is present, no forbidden fact is present, and the system abstains on questions that should be abstained on. Errored answers count as failures, and no question is dropped.
- **Statistics.**
  - Wilson 95% intervals per system.
  - Exact McNemar test on per-question pass or fail, because both systems answered the same questions.
- **Secondary metrics:** citation verification, abstention behaviour, cost per question, latency and tool calls.
- **Commitment:** whatever the result, including the agent losing, would be reported as it came out.

The questions are stratified across classes that stress different capabilities:

| Class | What it stresses |
|---|---|
| Single fact | Basic lookup |
| Multi-hop | Combining several documents |
| Aggregation | Combining many values |
| Temporal | Dates and sequences |
| Numeric | Number handling |
| Exact identifier | Exact lookups that embeddings handle badly |
| Disambiguation | Telling similar entities apart |
| Noisy OCR | Text damaged by OCR |
| Absence | Things that are not in the corpus |
| Unanswerable | Questions the system should decline |

---

## Results

| System | Pass rate (95% CI) | Cost per question | Latency p50 |
|---|---|---|---|
| **Single-shot RAG** | **68 / 100 = 68%** (58–76) | **$0.00049** | **1.5 s** |
| Multi-agent investigator | 62 / 100 = 62% (52–71) | $0.00787 (≈16×) | 39 s (≈26×) |

**Paired test.** Exact McNemar on per-question outcomes gives **p = 0.31**. The six-point difference is within noise. Neither system is shown to be better at answering, but one costs about sixteen times more.

**Why the absolute scores look low.** The scorer is strict. One missing required fact, one forbidden fact, or a failure to abstain on an unanswerable question fails the whole answer. The question set also deliberately includes absence, unanswerable, exact-identifier and noisy-OCR cases. The comparison between the systems is the point, not the absolute level.

---

## Decision and reasoning

1. **Ship the simple system.** With no measured quality gain, a 16× cost and a 26× latency increase cannot be justified for interactive question answering.
2. **Agents must earn their place.** The investigator stays experimental. A question class would move to agentic handling only after it shows a significant gain on a sealed test.
3. **Report negative results.** This result changed the roadmap. Building the investigator was still worthwhile: the test that rejected it is the reason the default is trustworthy.

## Limitations
- **Synthetic data.** A labelled corpus is not production traffic.
- **One sealed run per system.** Cloud models are not bit-for-bit deterministic. The dev split, with repeated runs, showed the same ordering.
- **Not powered for per-class claims.** Per-class differences are descriptive only, and no claim is made from them.
- **Scope.** The investigator is an experimental component and is not part of the product.
- **No retrieval metrics.** The test scores final answers. It does not separately measure retrieval quality (recall@k), so a retrieval miss and a generation miss count the same.
