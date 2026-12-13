# RAG vs agent: a pre-registered test

*The corpus and questions are **labelled synthetic data**, run through the real retrieval pipeline and live cloud models. No production data was used.*

**Question.** Does a multi-agent investigator answer document questions better than single-shot retrieval-augmented generation (RAG), enough to justify its cost?

**Answer.** It was not shown to be better. On 100 sealed questions over a 63-document corpus, a single-shot RAG control passed **68** and the investigator **62**; exact McNemar **p = 0.31**. The test was not powered to show the two are equivalent: the 95% interval on the difference runs from about 15 points worse to about 4 points better for the investigator. What decided it was cost: about **16×** more per question and about **26×** slower at p50.

**Decision.** The investigator stays experimental, outside the product. Neither arm is the product's assistant, which is a bounded tool-calling loop of up to five retrieval rounds (see the [platform write-up](../docs/sovereign-ai-platform.md#104-single-shot-rag-vs-a-multi-agent-investigator)); an arm for it was designed and not run.

---

## Systems compared

| | Single-shot RAG (control harness) | Multi-agent investigator |
|---|---|---|
| Shape | One hybrid search, then one generation call | LangGraph plan-and-execute graph |
| Steps | Retrieve → answer | Intake → planner → parallel hypothesis branches → join → critic → verifier → human review → finalise |
| Retrieval | Same retrieval service, over MCP | Same retrieval service, over MCP |
| Generation model | gpt-oss-120b | gpt-oss-120b, plus separate models for routing and critique |

Both systems used the **same corpus (63 labelled-synthetic documents), the same retriever and the same generation model**. Only the orchestration differed. The control is a purpose-built single-shot harness, not the product's own assistant: arms for the product assistant were designed but not run.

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
- **Not fixed in advance:** a margin for "no worse" or a power calculation. The test can show a difference; it cannot show equivalence.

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

**Paired outcomes** (same 100 questions):

| | Investigator passed | Investigator failed |
|---|---|---|
| **RAG passed** | 53 | 15 |
| **RAG failed** | 9 | 23 |

Exact McNemar on the 24 discordant questions gives **p = 0.31**. Investigator minus RAG is −6 points, 95% interval about −15.5 to +3.5 (Wald interval for paired proportions). Neither system is shown to be better at answering; one costs about sixteen times more.

**Why the absolute scores look low.** The scorer is strict. One missing required fact, one forbidden fact, or a failure to abstain on an unanswerable question fails the whole answer. The question set also deliberately includes absence, unanswerable, exact-identifier and noisy-OCR cases. The comparison between the systems is the point, not the absolute level.

---

## Decision and reasoning

1. **Do not ship the investigator.** With no measured quality gain, a 16× cost and a 26× latency increase cannot be justified for interactive question answering. The product keeps its bounded tool-calling assistant, which this test did not measure.
2. **Agents must earn their place.** The investigator stays experimental. A question class would move to agentic handling only after it shows a significant gain on a sealed test.
3. **Report negative results.** This result changed the roadmap. Building the investigator was still worthwhile: the test that rejected it is the reason the default is trustworthy.

## Limitations
- **Synthetic data.** A labelled corpus is not production traffic.
- **One sealed run per system.** Cloud models are not bit-for-bit deterministic. The dev split (20 questions, three runs each) showed the same ordering.
- **Underpowered for equivalence.** 24 discordant questions cannot rule out an investigator up to about 4 points better.
- **Not the shipped assistant.** Both arms are purpose-built; the product's tool-calling assistant was not run.
- **Not powered for per-class claims.** Per-class differences are descriptive only, and no claim is made from them.
- **Scope.** The investigator is an experimental component and is not part of the product.
- **No retrieval metrics.** The test scores final answers. It does not separately measure retrieval quality (recall@k), so a retrieval miss and a generation miss count the same.
