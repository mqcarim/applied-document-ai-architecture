# Screening pipeline

The 12-node LangGraph pipeline: where models sit, where code decides, and how failure is handled. Write-up: [agentic-screening-service.md](../docs/agentic-screening-service.md).

```mermaid
flowchart TD
    N1["1 intake"] --> N2["2 fetch<br/>read-only from system of record"]
    N2 --> N3["3 checks<br/>ID checksum · decoded fields · dates · form score"]
    N3 --> N4["4 prior<br/>diff vs earlier submissions"]
    N4 --> N5["5 read · Reader agent<br/>vision LLM, three ID reads"]
    N5 --> N6["6 guard<br/>three-tier injection screen"]
    N6 --> N7["7 claim_matrix<br/>supported · contradicted<br/>unverifiable · n/a"]
    N7 --> N8["8 assess · Assessor agent<br/>advisory, de-identified input"]
    N8 --> N9["9 verify · Verifier agent<br/>different model family"]
    N9 --> N10{"10 policy<br/>deterministic gate"}
    N10 --> REC
    subgraph REC["Recommendation: exactly one, by precedence"]
        direction LR
        R1["Investigate"] ~~~ R2["Needs review"] ~~~ R3["Not recommended"] ~~~ R4["Consider"] ~~~ R5["Proceed"]
    end
    REC --> N11["11 report<br/>templated, neutral wording"]
    N11 --> N12["12 write_back<br/>dry run · kill switch · revert"]

    subgraph G6["Guard tiers"]
        T1["Code: hidden text<br/>white · tiny · off-page · zero-width"] --> BLK["strong hit: block → investigate"]
        T1 --> WRN
        T2["Anchored regex"] --> WRN["warn → consider"]
        T3["Prompt Guard 2 classifier"] --> WRN
    end
    N6 -.- G6

    ERR["Any node raises"] -. "skip to write_back<br/>Error status" .-> N12
    N12 -.- STORE[("SQLite: checkpoint after every node<br/>hash-chained ledger of every call and decision")]
```

**How to read it**
- **Models do four jobs.** They read (node 5), classify transcripts for injection (guard tier 3, node 6), assess (node 8) and check the assessment (node 9). Nodes 1 to 4, 7 and 10 to 12, and guard tiers 1 and 2, are plain code.
- **Code decides.** The gate (node 10) never reads the Assessor's scores, and the Verifier can only lower confidence. Strong guard tier 1 hits are the only ones that can block on their own.
- **Failures end in an Error status.** Any exception ends the run with an explicit Error status for a person, never with a recommendation.
- **Every node is checkpointed.** State is saved after every node, and every model call and decision is appended to the hash-chained ledger.
