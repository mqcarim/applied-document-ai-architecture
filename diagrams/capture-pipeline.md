# Capture pipeline

From intake to a decision, with the few-shot learning loop. Write-up: [sovereign-ai-platform.md §3–5](../docs/sovereign-ai-platform.md#3-the-capture-pipeline).

```mermaid
flowchart TD
    IN["Intake<br/>watched folder or upload<br/>content-hash de-duplication"] --> SPLIT["Split on separator barcodes<br/>named barcodes fill index fields"]
    SPLIT --> READ{"Born-digital PDF?"}
    READ -- "yes" --> TXT["PDF text layer"]
    READ -- "no" --> OCR["OCR sidecar<br/>RapidOCR, English recogniser"]
    TXT --> PROMPT
    OCR --> PROMPT["Build prompt<br/>instruction → JSON shape → few-shot<br/>→ fields → line items → OCR text"]
    FS[("Few-shot store<br/>pgvector, MiniLM 384-d")] -- "3 nearest corrections<br/>per field, same template" --> PROMPT
    PROMPT --> EXT["LLM extraction<br/>JSON mode, low temperature"]
    EXT --> CONF["Per-field confidence<br/>OCR match · token overlap · OCR confidence"]
    CONF --> BAND["Document band = worst field band"]
    BAND --> FLOOR{"Completeness floor<br/>(escalate only)"}
    FLOOR -- "extraction failed, empty,<br/>or header answer truncated" --> RED["Red: exception queue"]
    FLOOR -- "required field blank or<br/>line-item answer truncated" --> AMB
    FLOOR -- "no escalation" --> B{"Band"}
    B -- "green" --> AUTO["Auto-approved<br/>to vault and workflow"]
    B -- "amber" --> AMB["Amber: verification desk"]
    B -- "red" --> RED
    AMB --> HUMAN["Reviewer confirms<br/>or corrects fields"]
    RED --> HUMAN
    HUMAN --> APPROVED["Approved<br/>to vault and workflow"]
    HUMAN -- "corrections<br/>(queued, background worker)" --> FS
```

**How to read it**
- **Confidence is grounded in the page.** It measures whether the value appears in the OCR text, not how sure the model was.
- **The floor can only escalate.** An AI failure, an empty answer or a truncated header answer goes red. A blank required field or a truncated line-item answer goes at least amber, and so does a line-item list shorter than the rows counted on the page, on templates that declare how to recognise a row. A failed extraction therefore cannot be auto-approved. This floor was added after the [fail-open defect](../benchmarks/extraction-benchmark.md#case-study-the-fail-open-defect).
- **Corrections become examples.** Reviewer corrections are retrieved for later documents of the same template.
