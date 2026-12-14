# LLM gateway

The middleware chain that every gateway call passes through, and when fallback is allowed. Write-up: [sovereign-ai-platform.md §7](../docs/sovereign-ai-platform.md#7-the-llm-gateway).

```mermaid
flowchart TD
    CALLER["Caller<br/>workflow step · agent<br/>capture · embeddings"] --> LOOP{"Next configured<br/>endpoint"}

    subgraph CHAIN["Per endpoint: middleware chain (Microsoft.Extensions.AI), outermost first"]
        direction TB
        KS["1 Kill switch"] --> SOV["2 Sovereignty gate<br/>declared tier vs<br/>endpoint egress"]
        SOV --> CR["3 Credits<br/>reserve, then settle"]
        CR --> PROV["4 Provenance<br/>call ledger"]
        PROV --> RES["5 Resilience<br/>retry with backoff"]
        RES --> AD["6 Provider adapter<br/>Groq · Azure OpenAI · Ollama"]
    end

    LOOP --> KS
    AD -- "success" --> OK["Response"]
    AD -. "provider failure only" .-> LOOP
    KS -- "stopped" --> REFUSE["Refused<br/>no fallback"]
    SOV -- "most restricted tier,<br/>non-local endpoint" --> REFUSE
    CR -- "no credit" --> REFUSE
```

**Rules the diagram encodes**

| Situation | Outcome | Fallback? |
|---|---|---|
| Provider error or timeout | Retry, then the whole chain runs again for the next configured endpoint | Yes |
| Kill switch active | Refused immediately | No |
| Most restricted data tier, non-local endpoint | Refused in every mode | No |
| Middle tier, no documented basis for cloud | Refused in enforce mode. In audit mode, the appliance default, it is recorded as would-block and proceeds | — |
| Credit reservation fails | Refused; dependent workflow instances pause | No |

Since December 2026 the gateway also has a redaction stage and input and output checks, described in the write-up; the diagram shows the six original stages.

Fallback never routes around a control. A call stopped on purpose stays stopped.
