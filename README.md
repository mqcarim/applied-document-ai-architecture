# Applied Document AI: architecture and evaluation

[![reference](https://github.com/mqcarim/applied-document-ai-architecture/actions/workflows/reference.yml/badge.svg)](https://github.com/mqcarim/applied-document-ai-architecture/actions/workflows/reference.yml)

**Qasim Carim** · AI Solutions Architect & Applied AI Engineer · Johannesburg · [LinkedIn](https://www.linkedin.com/in/qasimcarim)

How I design document-AI systems that cannot quietly approve the wrong thing: models read, code
decides, every failure escalates to a person, and the main design decisions are settled on fixed
datasets, with what was not measured named as such. Two systems I designed and built, one in
internal use and one live at small scale, explained at architecture level with the benchmarks
behind them, their negative results, and a tested package of the core patterns.

```mermaid
flowchart LR
    D[Documents] --> R["Read<br/>vision / OCR + LLM"]
    R --> G["Guard<br/>hidden text, injection"]
    G --> C["Check<br/>claim matrix, OCR grounding"]
    C --> X{"Decide<br/>deterministic code"}
    X -->|confident and complete| A[Auto-route]
    X -->|anything missing, failed or doubtful| P[Person reviews]
    R -. every model call .-> GW[["Gateway: kill switch, data-sovereignty tier,<br/>cost reservation, narrow fallback"]]
    X -. every decision .-> L[("Hash-chained audit ledger")]
```

## Three results

1. **A benchmark found a fail-open defect on its first run, after four months latent.** When the
   AI extraction returned nothing, documents were banded green from barcode fields alone and
   auto-approved. Fixed the same day; a second code path with the same flaw was found two days later
   and fixed the day after.
   Real-world impact could not be determined, and the write-up says so.
   [Case study](benchmarks/extraction-benchmark.md#case-study-the-fail-open-defect)
2. **No honest submitter was accused: 0/20 false contradictions** on held-out synthetic packs
   (95% CI 0–16%), re-checked by a release gate run by hand before each reading change. On 100
   real human decisions it abstained on 25 and agreed at chance on the rest (kappa 0.0), as
   expected: it checks evidence, people judged fit. [Screening service](docs/agentic-screening-service.md#121-deterministic-decision-gate-vs-llm-judgment)
3. **A multi-agent investigator was not shown to beat single-shot RAG** (62/100 vs 68/100,
   McNemar p = 0.31) and cost about 16× more, so it did not ship. The test could not rule out a
   small gain for the agent, and says so. [RAG vs agent](benchmarks/rag-vs-agent-test.md)

**Limitations are tracked, and some have been fixed.** The platform write-up lists what was fixed after first publication, with dates and measured effects, and what is still open, including redaction, which still costs some accuracy. After a December 2026 precision fix the release gate still fails both synthetic re-runs (by one new error in one, two documents in the other), though the two repeatable auto-approved errors traced to masking are gone. [Fixed and open items](docs/sovereign-ai-platform.md#11-known-limitations-and-next-steps)

**What you can run and check here:** [`reference/`](reference/), five of the safety patterns as
a small package: 127 tests and strict type checks. A generated mutation run kills 609 of 642
mutants (94.9%); every one of the 33 survivors is listed with the reason it is left alive
([register](reference/MUTATION_SURVIVORS.md)), and the run found and fixed a real crash. CI also
applies 22 hand-written breaks on every push. The evaluation method is reproducible end to
end in [grounded-qa-lab](https://github.com/mqcarim/grounded-qa-lab), a public lab with its own
data, pre-registration and CI. The production results above rest on private evidence files; the
numbers are aggregates from them, labelled synthetic or real.

## The systems

| | Document and workflow platform | Document screening service |
|---|---|---|
| What | On-premises appliance: capture, OCR, LLM extraction, permission-aware RAG, workflows; 14 containerised services in a standard install (16 with two optional profiles) on commodity CPU hardware | Checks whether a submission's documents support what was declared; fixed 12-node LangGraph pipeline, deterministic decision gate |
| Status | Running in internal use; no end-customer deployments | Live as of December 2026: 25 results written back so far, after a 100-submission dry-run replay with 0 errors |
| Role | Sole architect and developer | Sole architect and developer |
| Write-up | [Platform](docs/sovereign-ai-platform.md) | [Screening service](docs/agentic-screening-service.md) |

## Decision records

1. **Code decides; the model only advises.** A screening outcome must be explainable and
   repeatable, so the recommendation is a pure function of a claim matrix. The LLM's advisory
   scores separated real outcomes with AUC 0.57 (CI 0.45–0.68), not distinguishable from chance,
   and the gate never reads them. [12.1](docs/agentic-screening-service.md#121-deterministic-decision-gate-vs-llm-judgment)
2. **Never contradict on evidence a person could not read.** A contradiction needs a legible
   document; an identity contradiction needs three concordant checksum-valid reads. Result: 0/20
   false contradictions and 15/20 planted discrepancies caught; the 5 missed were missing
   documents, so the rules cost no recall on this set; their cost on the error they guard
   against (a wrong, checksum-valid number read the same way twice) is unmeasured. [12.2](docs/agentic-screening-service.md#122-recall-vs-false-contradictions)
3. **Agents must earn their place.** The investigator above stays experimental; the product's
   assistant is a bounded tool-calling loop of at most five rounds. [10.4](docs/sovereign-ai-platform.md#104-single-shot-rag-vs-a-multi-agent-investigator)
4. **CPU appliance, cloud models behind a sovereignty gate.** A 7B local model got 51.4% of header
   fields against 88.9% for cloud, at about 208 s a document (12 synthetic documents), so local
   inference is kept for data that must not leave the box, not as a saving. [10.1](docs/sovereign-ai-platform.md#101-cpu-only-appliance-vs-gpus)
5. **Permissions, vectors and full text in one PostgreSQL query.** The access check runs before
   either branch ranks, so nothing the caller may not read is ever a candidate; RRF with k = 60.
   The same design is measured in grounded-qa-lab, where filtering only citations still leaked
   64/400 answers and in-query filtering leaked none. [10.2](docs/sovereign-ai-platform.md#102-pgvector-inside-postgresql-vs-a-separate-vector-database)

## Reading-path study

Should the screening service read documents with cloud vision, or with cheaper or local stacks?
Correct answers on synthetic documents, k/n with 95% Wilson intervals (answers are clustered
within documents, so these intervals are optimistic). Local vision ran on a 100-document subset,
where cloud vision scored 86.7% on identity documents.

| Stack | Identity documents | Qualifications | Supporting documents | Honest packs wrongly flagged |
|---|---|---|---|---|
| Cloud vision (reference) | 526/600 = 87.7% (84.8–90.1) | 80/80 = 100% (95.4–100) | 140/140 = 100% (97.3–100) | 0/40 |
| OCR + cloud text model | 422/600 = 70.3% (66.6–73.9) | 80/80 = 100% (95.4–100) | 140/140 = 100% (97.3–100) | 0/40 |
| OCR + local text model | 445/600 = 74.2% (70.5–77.5) | 80/80 = 100% (95.4–100) | 46/140 = 32.9% (25.6–41.0) | 0/40 |
| Local vision model | 148/180 = 82.2% (76.0–87.1) | 40/40 = 100% (91.2–100) | 4/69 = 5.8% (2.3–14.0) | 0/10 |

No stack met the pre-registered rule to replace vision; each failed on accuracy (gap bound over 3
points) or coverage on real packs (over 5 points more "could not check"). The verdict matrix,
method and limits are in the [study](benchmarks/reading-path-study.md).

## Repository map

```text
docs/         the two architecture write-ups
diagrams/     platform, capture pipeline, LLM gateway, screening pipeline (Mermaid)
benchmarks/   extraction benchmark and postmortem, reading-path study, RAG vs agent, release gate
reference/    the runnable reference package, with tests, type checks and a mutation check in CI
```

## How this was built

I designed both systems, set their requirements and acceptance tests, ran them, and made every
decision recorded here. I built them with AI coding agents, mainly Claude Code (Anthropic's coding
agent), as pair programmers: I directed the work, reviewed the changes and owned the results.
The write-ups were drafted the same way from my repositories and notes. The `reference/` package
was written by Claude Code from the public write-ups only; the agent was instructed not to open the
private code, and the modules differ from it in structure and detail. Every figure was checked
against a private evidence file that records its source. Reviews of this repository were run by
separate Claude instances briefed as sceptical hiring reviewers, not by people; the fixes are in
the commit history.

## Scope and confidentiality

- **Here:** architecture-level descriptions, aggregate results, and a reference package written
  for this repository. Pseudocode describes the private logic in outline; no code is copied.
- **Not here:** source code, prompts, test fixtures, raw benchmark data, real documents, personal
  data, deployment configuration or exact security settings.
- **Numbers:** aggregates from the runs described. Synthetic datasets are labelled synthetic;
  real-data figures are agreement or completion rates, never accuracy.

## Licence

Documentation: [CC BY 4.0](LICENSE). Code in `reference/`: [Apache-2.0](reference/LICENSE).
