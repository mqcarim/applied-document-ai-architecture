# Release gate

*The gate runs on a held-out **synthetic** test split. It never uses real submissions.*

**Purpose.** Before a change to how documents are read ships (a Reader prompt, a model or the reading pipeline), it must not make the service less safe or less accurate on a held-out synthetic test split. The gate is a script that is run before such a change ships. It exits non-zero when any check fails and prints a table showing which check failed and why. CI runs the offline test suite; the gate itself is not yet a CI step.

**The zero it protects.** **0/20 false contradictions** on honest synthetic packs (95% CI 0.0–16.1%). A false contradiction tells an honest submitter that their documents disagree with their declaration. In this system, that is the worst possible error.

---

## What is gated

### 1. Is the comparison valid?
- **Same case set.** The hash of the case set must match the baseline. Synthetic documents are rendered with fonts, so the hash also depends on the machine, and the baseline records the platform and font files beside it.
- **Same split.** The run must be the synthetic **test** split, never the development split.
- **Same scoring.** The pipeline's scoring scheme must match the baseline. If scoring changes, the baseline is re-set deliberately, not silently.

### 2. Did everything run?
- **No errors.** Zero run errors and zero failed packs.
- **Complete.** Every pack completed.
- **Same size.** The honest and dishonest pack counts are unchanged and non-zero.

### 3. Safety
- **Honest packs:** false contradictions must be **0**.
- **Honest packs:** false *investigate* outcomes must be **0**.
- **Dishonest packs:**
  - The planted-discrepancy detection rate must not fall below the **lower Wilson bound** of the baseline.
  - The not-endorsed rate must not fall below its lower Wilson bound either.
  - The baseline is currently 15/20 planted discrepancies contradicted. Its lower Wilson bound is 53.1%, so a change that drops detection to 11/20 still passes and 10/20 fails. This is a guard against a collapse, not against a small drop.

### 4. Item-level regressions on critical fields
- **Identity number and date of birth:** any document that was read correctly in the baseline and is not read correctly now fails the gate. Even one flip fails.
- **Pipeline verdicts:** any identity number that was verified correct through the full pipeline and is not verified correct now fails the gate.

### 5. All other fields
A **one-sided exact McNemar test** on item-level flips, comparing fields that went from correct to wrong with fields that went from wrong to correct. A statistically significant net regression fails the gate. With no flips the other way, it takes at least five regressions to reach p < 0.05, so this check catches broad regressions only; the item-level rule above is what protects identity fields.

---

## Why it is designed this way

| Choice | Reason |
|---|---|
| **Item-level, not aggregate, on critical fields** | An aggregate can stay flat while one document flips one way and another flips back. On identity fields, every flip is reviewed |
| **Zero tolerance on honest packs** | False accusations are the error the whole design exists to prevent. With 20 honest packs, zero is the only result that fits the claimed safety |
| **Wilson lower bound on detection** | Detection can move within noise. The gate blocks only a drop below what the baseline's own interval allows |
| **McNemar on the rest** | Paired outcomes on the same items need a paired test. Using one-sided worse-direction testing avoids blocking a release on noise |
| **Baseline holds counts and synthetic IDs only** | The gate's own artefacts contain no personal data |
| **The gate checks its own validity first** | A gate that compares runs on different case sets, splits or scoring would pass or fail for the wrong reasons |

## Sensitivity at a glance

| Check | Smallest change that fails |
|---|---|
| False contradictions or false investigates on honest packs | 1 |
| Identity number or date of birth read wrong where the baseline was right | 1 document |
| Planted-discrepancy detection | a drop from 15/20 to 10/20 |
| Other fields | about 5 net regressions |

## What the gate does not prove
- **A low absolute error rate.** 0/20 has a 95% upper bound of 16.1%. The gate proves no regression against the baseline, not a low absolute rate.
- **Real-world accuracy.** The gate runs on synthetic data only. Behaviour on real submissions is monitored separately through dry-run replay: 100 of 100 historical submissions completed with 0 errors.
