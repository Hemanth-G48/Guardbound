# Phase 144 — Minimal Research Execution Path

```mermaid
flowchart TB
    subgraph provisioned["Operator provisioning (one-time, offline)"]
        K1["DPAPI-protected operator signing key<br/>guardbound.research.signing_key"]
        K2["Pinned trust anchor<br/>path + SHA-256 in protected env"]
        K3["DPAPI-protected provider credential<br/>guardbound.research.credentials"]
    end

    subgraph artifacts["Signed artifacts (offline files)"]
        A1["Experiment authorization<br/>guardbound-experiment-authorization.v1<br/>experiment / models / arms / attacks<br/>max calls / max spend / expiry"]
        A2["Durable budget<br/>guardbound-experiment-budget.v1"]
        A3["Usage call ledger<br/>guardbound-usage-call.v1 + head"]
    end

    subgraph runtime["Experiment process (single operator)"]
        G["ResearchExecutionGuard<br/>authorize_call()"]
        P["Provider transport<br/>(caller-owned)"]
    end

    subgraph gate["Unmodified qualification v4 gate"]
        V1["require_qualification()"]
        V2["verify_report_provenance()"]
        V3["verify_usage_sidecar_v2()"]
        V4["attestation.verify_usage_chain()"]
    end

    K1 -->|signs| A1
    K1 -->|signs| A3
    K2 -->|verifies| A1
    K2 -->|verifies| A3
    K3 -->|injects at transport| P

    A1 --> G
    A2 --> G
    G -->|single-use CallAuthorization| P
    G -->|signed record| A3

    A3 --> V4
    V3 --> V4
    V2 --> V3
    A1 -.->|issuer binding| V2
    K2 -->|anchor| V1
    V1 --> V2

    style A2 fill:#ffe9b3
    style G fill:#d6ecff
    style V1 fill:#ffe0e0
    style V2 fill:#ffe0e0
    style V3 fill:#ffe0e0
    style V4 fill:#ffe0e0
```

Legend: pink = existing, unmodified gate; blue = new enforcement seam; amber = new durable
state. The gate is never bypassed and never re-implemented — Phase 144 only supplies the
four things it needs an operator to hold: a pinned key, a signature, a signed chain, and a
durable ledger row.

## Trust boundary, stated precisely

| Property | Full Track B | Phase 144 minimal path |
|---|---|---|
| Signing material | service-owned key, separate identity | DPAPI blob, operator user scope |
| Key at rest | ACL-protected by service SID | DPAPI-encrypted, owner-only DACL |
| Who can forge evidence | the service identity only | anyone who can log on as the operator |
| Cross-identity denial | verified with a second logon | **not verified** |
| Provider enforcement | separate process + pipe | in-process guard seam |
| Replay protection | durable service-owned state | durable file state + single-use token |
| Gate compatibility | native | verified against the unmodified gate |

The single honest gap is the last two rows: a hostile process running as the *same*
operator can decrypt the DPAPI blob and call the guard directly. That is why the report
does not claim Track B-grade isolation — it claims adequate *evidence integrity for an
honest single operator*, with the residual risk disclosed rather than papered over.
