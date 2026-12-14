# Extraction benchmark

*All documents in this benchmark are **synthetic**. No customer documents were used.*

**Question.** How accurate is the capture pipeline end to end? How often does it approve a wrong document without a person seeing it? And which changes actually help?

**Headline**
- Benchmark-driven changes raised fully correct documents from **29/60 (48%) to 39/60 (65%)**; each configuration was run twice with the same result.
- Setting reasoning effort to *low* cut model cost from **$2.55 to $1.31 per 1,000 documents** and removed every truncated answer.
- The benchmark found a **fail-open defect** that had been latent for about four months and that monitoring had missed ([case study](#case-study-the-fail-open-defect)).

---

## Method

### Dataset
- **Documents.** 60 synthetic delivery notes, generated from a seed and rendered in several variants: clean, scanned, degraded, long, and without a QR code.
- **Ground truth.**
  - **Header fields:** 6 per document (document number, order number, account number, date, customer name, delivery address).
  - **Line items:** 268 in total (SKU, quantity, unit, description).

### Harness
Documents are dropped into a dedicated evaluation folder and run through the **live pipeline**: the same intake, OCR, extraction, confidence and routing code that real documents use. A scorer compares the output with the ground truth.

**Metrics**

| Metric | Definition |
|---|---|
| Fully correct | Every header field correct |
| Straight-through | Share of documents banded green (auto-approved) |
| Silent error | A document with a wrong value that was still auto-approved. This is the metric that matters most |
| Error catch rate | Share of wrong documents that were sent to a person |
| Field accuracy | Per header field |
| Line-item recall | SKU, quantity and unit all correct |
| Calibration | Observed accuracy within each confidence bin |
| Latency | p50 and p90, from file drop to result |

### Discipline
- **Each change was run twice.** That shows the noise floor, so a difference has to be larger than the run-to-run variation before it counts.
- **Threshold changes are replayed first.** They run offline against stored results before anyone changes live thresholds.
- **Like-for-like comparisons only.** When a run loses documents, results are compared on the documents both runs completed, and lost documents are reported on their own line.

---

## Results

### Changes driven by the benchmark

| Change | Effect | Evidence |
|---|---|---|
| English OCR recogniser (the default dropped the spaces between words) | Fully correct documents **29/60 → 39/60** (48%, 95% CI 36–61, to 65%, 52–76); multi-word values found verbatim **12.2% → 87.8%**; character error rate **10.9% → 5.1%** | Each configuration run twice, same rates both times. No paired test was computed; the intervals overlap, so the repeat is the main evidence |
| Reasoning effort *low* on the reasoning model | Truncated or failed calls **6–8 per run → 0**; cost **$2.55 → $1.31** per 1,000 documents | Reasoning tokens shared the output budget and crowded out the answer on long documents |
| Completeness floor (fail closed) | Silent errors **17 → 13**; error catch rate **50% → 65%** | Like-for-like on the 58 documents both runs completed |

### Current state
Representative run on the reasoning model at low effort, with English OCR:

| Measure | Result |
|---|---|
| Documents completed | 60 / 60 |
| Straight-through (green) | 75% |
| Fully correct | 65% |
| Silent errors (wrong but auto-approved) | 7, which is 16% of green documents |
| Error catch rate (wrong documents sent to a person) | 67% |
| Field accuracy | document number 100%, account number 98%, date 93%, customer name 90%, delivery address 87%, order number 77% |
| Line-item recall (SKU + quantity + unit) | 93% |
| Field accuracy by variant | clean 100%, scanned 97%, degraded 54% |
| Latency | about 13–14 s p50 and 25–30 s p90, end to end |
| Cloud cost | about $0.00152 per document |

### Calibration: a negative finding
In the 0.95–0.99 confidence bin, observed accuracy was only **22 of 35 fields (63%, 95% CI 46–77)**, and the bins are not monotonic: a lower bin did better on 4 fields. The confidence score measures whether the value appears on the page, not whether it is right. A value can be printed on the page and still be in the wrong field.

What this means in practice:
- Thresholds alone cannot remove silent errors.
- The score is used only together with worst-field banding and the completeness floor.
- Live confidence is still uncalibrated, and is listed as a [known limitation](../docs/sovereign-ai-platform.md#11-known-limitations-and-next-steps).

**Offline calibration (December 2026, synthetic, header fields only).** An isotonic calibration fitted on a train split and scored on a held-out split reduced expected calibration error from **0.093 to 0.027** and the Brier score from 0.0859 to 0.0745. 5-fold cross-validation grouped by document gave a smaller gain: about **0.135 to 0.085**. Replayed at the live thresholds and scored only on documents the calibrator was not fitted on, across two runs of 60 documents, silent errors fell from 6 to 4 while auto-approved (green) documents fell from 90 to 72–74 of 120, so the safer result means fewer documents are auto-approved. It is not deployed.

### After the December 2026 defect fixes

The same 60 synthetic documents were run again after the fixes described in the [platform write-up](../docs/sovereign-ai-platform.md#11-known-limitations-and-next-steps). The unredacted run above (r2) is the comparison.

**PII redaction.** The first version of the redaction gate discarded its placeholder map, so callers received placeholders instead of values. This version was deployed for under a day before this benchmark run caught it:

| Run | Redaction | Fully correct | Silent-error documents |
|---|---|---|---|
| r2 | none | 65% | 7 |
| r4 | first version, placeholders returned to callers | **7%** | 20 |
| r5 | restored on the box, default recogniser set | **32%** | 11 |
| r6 / r6b | restored on the box, the appliance's narrower policy | **61.7% / 63.3%** | 7 / 6 |
| r8 / r8b | as r6, plus the recogniser precision fix | **65.0% / 61.7%** | 7 / 5 |

With the default recogniser set, in run r5 three recognisers built for identity numbers, licence numbers and dates fired 2,069, 695 and 860 times, mostly on SKUs, serials, order and account numbers and dates. The appliance then moved to a narrower, owner-approved set of recognisers aimed at personal identifiers; names of people are still masked. The release gate **still fails** r6 and r6b: two auto-approved header errors repeat in both. They were first read as the cost of masking names; the cause was later found to be the name recogniser masking words that are not names (see below). This is an open limitation, not a pass.

The precision fix (r8, r8b) stopped the name recogniser masking document vocabulary, part numbers and text across layout columns. Every capture call in both runs passed the redaction check (194 of 194; none had before), and the two repeatable errors were gone. Judged against the unredacted baseline, the gate still fails both runs. In r8, one new header error appeared in a prompt where nothing was masked, so masking is unlikely to be the cause; the same document was read correctly in r8b. In r8b, fully correct fell by two documents: three customer names that contain a masked place name came back empty and were routed to review, not auto-approved. The gate's zero tolerances were measured on unredacted runs, so on 2026-12-14 the gate was split by configuration: redacted runs are now judged against a redacted baseline (r8b) with a noise floor taken from the r8/r8b pair, and the unredacted baseline is kept for unredacted runs. The redacted pair is noisier: fully correct differed by 3.3 points and the share of wrong documents caught by 11.6 points, against 0 and 0 for the unredacted pairs, so from one pair the gate cannot detect a smaller drop in either. The rule against any new auto-approved error is not relaxed, and r8 judged against r8b still fails it on one document. More identical redacted runs are needed before the floor means much.

**Line-item completeness floor.** Line-item-only silent errors were 4 in the baseline, 2 in r6 and 1 in r6b; line-item recall was 91.8% and 92.9% against 92.5%, within noise. After the precision fix, line-item-only silent errors were 3 and 2, and line-item recall 93.3% and 92.2%. The gate's line-item checks passed.

**Few-shot A/B.** Two runs with few-shot off (r6, r6b) and two with it on (r7, r7b), with 11 corrections from a separate synthetic batch. Fully correct: 61.7% and 63.3% off, 65.0% and 61.7% on; silent-error documents 7 and 6 off, 4 and 7 on. At document level the runs are within noise. The two targeted fields improved in both runs with examples: date 57 to 60 of 60 and order number 46 to 49 of 60. See [few-shot learning](../docs/sovereign-ai-platform.md#5-few-shot-learning-from-reviewer-corrections).

### On-box comparison
The same prompts were sent to a 7-billion-parameter local model on CPU and to the cloud pipeline, using 12 of the synthetic documents:

| Pipeline | Header fields correct | Time per document |
|---|---|---|
| Local, CPU | 51.4% | about 208 s |
| Cloud | 88.9% | — |

Local inference is therefore a sovereignty option, not a cost saving.

---

## Case study: the fail-open defect

*Blameless postmortem, condensed. The impact figures come from the synthetic benchmark; real-world impact could not be determined (see Impact).*

**Summary.** When the AI extraction step returned nothing, the document's band was computed from its barcode fields alone. It came out green, and the document was auto-approved with its AI fields empty. The defect was latent for about four months. The benchmark found it on its first run; no alert, metric or review had caught it.

**Timeline**

| Date | Event |
|---|---|
| 2026-06-27 | Band patching for barcode fields introduced (reworked 06-30); the defect starts here |
| 2026-11-05 | Synthetic benchmark built and first run; 5 green documents with a required field missing; fixed and released the same day |
| 2026-11-07 | A second code path that makes the same decision found without the fix |
| 2026-11-08 | Second path fixed; error logs made safe for personal data |

Detection latency: about four months from introduction, zero days from the benchmark's first run.

**Trigger.** A provider withdrew the extraction model, and every AI call began to fail. On the synthetic benchmark, documents kept being approved anyway. There were no end-customer deployments at the time.

**Root cause.** Two faults combined:
1. **Banding.** The document band was the worst of its field bands, and the worst of zero AI fields evaluated to green. Barcode fields, which are reliable, were then patched green.
2. **Error handling.** An exception in the AI call was turned into an empty result, so the banding step had nothing to object to.

**Fix.** A completeness floor that can only escalate:
- An AI failure, an empty answer or a truncated header answer gives **red**. A truncated line-item answer gives at least **amber**.
- A blank required header field gives at least **amber**.
- Unit tests pin each rule.

**Impact of the fix,** like-for-like on the 58 documents both runs completed:

| | Before | After |
|---|---|---|
| Silent errors | 17 | 13 |
| Error catch rate | 50% | 65% |
| Lost (no output), own row | 0 | 2 |

The two lost documents had been silent errors before. They left the count without being fixed, which is why lost documents are reported separately rather than counted as improvements.

**Impact on real documents: not determinable.** The system had 13 sample dispatches in its history: 4 could be inspected (all had a working AI call; none was affected) and 9 could not. In-house installations run on separate machines that this investigation could not inspect, so their exposure is unknown. That is stated as unknown, not as zero.

**What went well**
- The benchmark caught the defect on its first run, the day it was built.
- The fix can only escalate a band, so it cannot introduce a new silent error.

**What didn't**
- The defect lived for four months because nothing measured the end-to-end decision on known-truth documents until then.
- A second code path that produces bands had the same defect. A search for the same pattern found it two days after the first fix, and it was fixed the next day.

**Lessons**
- **"Worst of nothing" needs a defined value, and it must be the unsafe one.** Any aggregation over an empty set in a safety decision should fail closed.
- **Never turn an exception into an empty result in a decision path.** Empty is a valid-looking answer.
- **Fix the class, not the instance.** Search every path that makes the same decision.
- **Guard it with a gate.** A benchmark that finds a defect should then gate releases, so the defect cannot come back unnoticed.

**Follow-ups**
- Alert on green documents with zero AI-sourced fields: done 2026-12-13.
- Alert on an AI failure on a green document, with a rise raised as a warning: done 2026-12-13. Alerts reach administrators as tasks, and delivery was proven with a test alert. The forced AI-outage drill was written but has not been run.
- Record the reason for each band with the result: done 2026-12-13.
- Make the synthetic benchmark a release gate: done in December 2026, as a pre-release check with a measured noise floor, run by hand.
- Extend the floor to line items: partly done; see the [limitations](../docs/sovereign-ai-platform.md#11-known-limitations-and-next-steps).
