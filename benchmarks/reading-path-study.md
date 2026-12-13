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
| c2 | **Accuracy** | Not worse than vision by more than **3 points**, judged on the one-sided 95% bound rather than the point estimate |
| c3 | **Coverage** | On real packs, leaves at most **5 points** more claims "could not check" than vision (point estimate) |
| c4 | **Cost or data egress** | Must be cheaper, or keep data on the machine |

All four: "can replace". Safe and cheaper (or less egress) but failing c2 or c3: "can assist", meaning a support-only first pass. A condition that was not measured never passes.

Rates are reported as k/n with 95% Wilson intervals. Every published number is generated from the metrics file and checked against it by a script, so the report cannot drift from the data.

### Changes made after preliminary results
Two changes were made, both to scoring only, and both applied equally to every stack:
- **Identity values** are scored only on the submitter's own identity evidence.
- **Parsing:** values are scored only where the pipeline can parse them.

The changes are disclosed in the report.

---

## Results

Correct answers on synthetic documents, as k/n with 95% Wilson intervals. The study used the whole
synthetic set, development and test splits together (80 packs, 40 of them honest); the
[release gate](release-gate.md) uses only the test split. Local vision ran on a 100-document subset
because of time; that cut was recorded before its run. On that same subset, vision read 86.7% of
identity answers, so the like-for-like gap is 4.5 points, not 5.5.

The Wilson intervals treat each answer as independent. Identity answers come four to a document
(150 documents), so they are clustered and the true intervals are wider; the verdicts below use
the one-sided bounds and real-pack bootstrap intervals from the full report.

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
- **OCR + cloud text** lost its ground on identity documents. On qualifications and supporting documents, it matched vision. On identity documents the local text model scored slightly higher than the cloud text model (74.2% against 70.3%); the intervals overlap and the study draws nothing from it.
- **Local stacks** read content well in places but failed on structure. In particular, dates came out in formats the pipeline does not accept, so they counted as "could not check". A shared date normaliser could recover that, but it is not built and the study claims nothing for it.
- **No fully local stack** met the safety, accuracy and coverage conditions for any document type.
- **A fifth arm**, the document-management system's own text layer, could be scored only on real packs (synthetic files could not be written into that system). It failed coverage for every document type and is not in the table.

### The verdict, condition by condition

Every stack passed safety (c1: 0 honest packs flagged, 0 wrong identity values accepted) and cost or egress (c4). What failed was accuracy (c2, gap bound in points, bar 3) or coverage (c3, excess "could not check" on real packs, bar 5):

| Document type | Stack | c2 accuracy bound | c3 coverage excess | Verdict |
|---|---|---|---|---|
| Identity | OCR + cloud text | FAIL +20.1 | pass −4.6 | can assist |
| Identity | OCR + local text | FAIL +16.5 | pass −4.3 | can assist |
| Identity | Local vision | FAIL +7.9 | not measured | can assist |
| Qualifications | OCR + cloud text | FAIL +3.3 | FAIL +14.3 | can assist |
| Qualifications | OCR + local text | FAIL +3.3 | FAIL +22.7 | can assist |
| Qualifications | Local vision | FAIL +6.3 | not measured | can assist |
| Supporting | OCR + cloud text | pass +1.9 | FAIL +15.9 | can assist |
| Supporting | OCR + local text | FAIL +73.3 | FAIL +52.6 | can assist |
| Supporting | Local vision | FAIL +97.4 | not measured | can assist |

On qualifications, local vision was level with vision on its 40 paired answers (it ran on a
100-document subset, so it has half the answers of the other stacks) and still fails c2, because with that sample the gap could be as large as the bound shows. That is the rule working as designed: a small sample cannot prove "no worse".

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
