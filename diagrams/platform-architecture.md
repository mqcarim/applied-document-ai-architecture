# Platform architecture

Services and data flow of the sovereign AI document and workflow platform, a CPU-only appliance whose Compose stack defines 16 containerised services (two behind optional profiles, so a standard install runs 14). Write-up: [sovereign-ai-platform.md](../docs/sovereign-ai-platform.md).

```mermaid
flowchart TD
    LAN["Office users<br/>local network"]
    REMOTE["Remote users"]
    SCAN["Scanners and<br/>watched folders"]

    subgraph EDGE["Edge"]
        TUN["Outbound-only tunnel<br/>no inbound ports"]
        RP["Reverse proxy<br/>rate limiting"]
    end

    subgraph APPS["Applications (.NET 8)"]
        CAP["Capture service<br/>split · extract · band"]
        DESK["Verification desk"]
        PORTAL["Portal<br/>vaults · workflow engine<br/>agents · hybrid RAG"]
        GW["LLM gateway<br/>kill switch · sovereignty<br/>credits · provenance"]
    end

    OCR["OCR sidecar (Python)<br/>RapidOCR · PDF text<br/>few-shot embeddings"]

    subgraph ISO["Local models (isolated network, pinned CPU sets)"]
        LLM1["Runtime A<br/>chat + embeddings"]
        LLM2["Runtime B<br/>batch extraction"]
    end

    PG[("PostgreSQL + pgvector<br/>documents · vectors · full text<br/>audit and credit ledgers")]
    CLOUD["Cloud models<br/>Groq · Azure OpenAI"]

    REMOTE --> TUN --> RP
    LAN --> RP
    RP --> PORTAL
    RP -- "upload" --> CAP
    SCAN --> CAP
    CAP -- "pages" --> OCR
    CAP --> DESK
    CAP -- "approved documents + fields" --> PORTAL
    CAP -- "extraction calls<br/>(gateway transport)" --> GW
    PORTAL -- "model and embedding calls" --> GW
    GW -- "local tiers" --> LLM1
    GW -- "local tiers" --> LLM2
    GW -- "permitted tiers only" --> CLOUD
    PORTAL --> PG
    CAP --> PG
    GW -- "call ledger" --> PG
```

**How to read it**
- **One door to the models.** Portal model and embedding calls pass through the gateway, and so do capture's extraction calls when capture is set to gateway transport, as drawn. The gateway decides whether a request may leave the appliance. The OCR sidecar's own small models run locally, outside it.
- **On an isolated network.** The two local model runtimes are pinned to separate CPU core sets and sit on a private network that only the services which need them can reach.
- **One database.** PostgreSQL holds relational data, vectors and full-text indexes, so permission checks and retrieval run in the same query.
- **Not shown:** BI dashboards, forms, cache and supporting services.
