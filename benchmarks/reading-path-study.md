# Reading-path study

*Accuracy figures come from **synthetic** documents with known ground truth. Real submissions were used only to measure agreement with the current reader, never accuracy.*

**Question.** In the screening service, how should documents be read? With a cloud vision model, as today, or with cheaper or fully local alternatives that keep pages on the machine?

**Answer.** Keep reading with cloud vision. No alternative met the pre-registered rule for replacing it.

---

## Method

### Candidate reading stacks

| Stack | How the page is read | Pages leave the machine? |
|---|---|---|
| **Vision (reference)** | Cloud vision model reads the page images | Yes |
| **OCR + cloud text** | Docling converts pages to text locally; a cloud text model (gpt-oss-120b) reads the text | Text only |
| **OCR + local text** | Docling text read by a small model on the machine | No |
| **Local vision** | A small vision model on the machine reads the images | No |

### Data
- **280 synthetic documents** across the document types the service reads (identity documents, qualifications, supporting documents), with known truth.
- **Synthetic honest and dishonest packs** for the safety condition.
- **A sample of real packs**, used only for agreement with today's reader and for the "could not check" rate.

### Pre-registered replacement rule
Before any results were seen, the rule was fixed. A stack may replace vision for a document type only if it passes **all four** conditions:

| # | Condition | Test |
|---|---|---|
| c1 | **Safety** | No honest pack wrongly flagged, and no wrong identity value accepted |
| c2 | **Accuracy** | Not worse than vision by more than a small, pre-set margin, judged on a one-sided confidence bound rather than the point estimate |
| c3 | **Coverage** | On real packs, does not leave materially more claims "could not check" than vision |
| c4 | **Cost or data egress** | Must be cheaper, or keep data on the machine |

Rates are reported as k/n with 95% Wilson intervals. Every published number is generated from the metrics file and checked against it by a script, so the report cannot drift from the data.

### Changes made after preliminary results
Two changes were made, both to scoring only, and both applied equally to every stack:
- **Identity values** are scored only on the submitter's own identity evidence.
- **Parsing:** values are scored only where the pipeline can parse them.

The changes are disclosed in the report.

---

## Results

Correct answers on synthetic documents, as k/n with 95% Wilson intervals. Local vision ran on a
100-document subset because of time; that cut was recorded before its run.

| Stack | Identity documents | Qualifications | Supporting documents | Honest packs wrongly flagged |
|---|---|---|---|---|
| **Vision (reference)** | **526/600 = 87.7%** (84.8–90.1) | 80/80 = 100% (95.4–100) | 140/140 = 100% (97.3–100) | 0/40 |
| OCR + cloud text | 422/600 = 70.3% (66.6–73.9) | 80/80 = 100% (95.4–100) | 140/140 = 100% (97.3–100) | 0/40 |
| OCR + local text | 445/600 = 74.2% (70.5–77.5) | 80/80 = 100% (95.4–100) | 46/140 = 32.9% (25.6–41.0) | 0/40 |
| Local vision | 148/180 = 82.2% (76.0–87.1) | 40/40 = 100% (91.2–100) | 4/69 = 5.8% (2.3–14.0) | 0/10 |

Supporting documents count only answers that are right **and** in a form the pipeline accepts. The
local stacks had the content right in 140/140 and 69/69, but wrote dates in formats the pipeline
rejects.

What happened with each alternative:
- **OCR + cloud text** lost its ground on identity documents. On qualifications and supporting documents, it matched vision.
- **Local stacks** read content well in places but failed on structure. In particular, dates came out in formats the pipeline does not accept, so they counted as "could not check". A shared date normaliser could recover that, but it is not built and the study claims nothing for it.
- **No fully local stack** met the safety, accuracy and coverage conditions for any document type.

**Total model cost** of the whole campaign was **R46.78**, tracked in the audit ledger.

---

## Decision

1. Reading stays on cloud vision for every document type. Nothing changes in production.
2. The closest alternatives may at most **assist**, as a first pass that escalates whatever they cannot decide. They may never replace vision.
3. Next candidates, not built: a shared date normaliser for local output, and a second cloud vision provider.

## Limitations
- **Small subsets.** Some stacks ran only on stratified subsets, or on fewer real packs, because of time. These cuts were recorded before the affected runs.
- **Agreement is not accuracy.** On real packs there is no ground truth, so a stack that disagrees with vision may be right or wrong.
- **CPU-only speed.** It was not fully measured for every local stack.
