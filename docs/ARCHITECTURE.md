# 🏗️ Arsitektur & Flowchart V0.4

## 1. Gambaran sistem

```mermaid
flowchart LR
    subgraph UI["User space · localhost"]
        Browser["Browser: dashboard"]
    end
    subgraph ENGINE["FastAPI single worker · synthetic only"]
        API["HTTP API"]
        Generator["TelemetryEngine"]
        Detect["Isolation Forest"]
        Evidence["Multi-source RCA"]
        Retrieval["TF-IDF RunbookIndex"]
        SLM["Local SLM adapter · optional"]
    end
    subgraph OBS["Docker observability"]
        Prom["Prometheus"]
        Alloy["Alloy"]
        Loki["Loki"]
        Graf["Grafana"]
    end
    Browser --> API --> Generator
    Generator --> Detect --> Evidence
    Generator --> Evidence
    Evidence --> Retrieval --> API
    API -.-> SLM
    Generator -->|/metrics| Prom --> Graf
    Generator -->|JSONL| Alloy --> Loki --> Graf
```

**Kunci:** detektor menjawab *ada yang aneh?*; RCA menjawab *dugaan penyebab berdasarkan sumber yang tersedia?*; runbook menjawab *apa yang harus diperiksa manusia?*; SLM hanya mengubah temuan menjadi teks.

## 2. Activity diagram sebuah incident

```mermaid
flowchart TD
    A["POST /api/demo/oomkill"] --> B["inject(): buat incident_id"]
    B --> C["Buat app log dan deployment marker jika relevan"]
    C --> D["tick(): generate metrics"]
    D --> E["AnomalyDetector.score(metrics)"]
    E --> F["Tulis synthetic event dan update gauges"]
    F --> G["Ambil events + app logs + deployments dalam incident_id yang sama"]
    G --> H["investigate(): assign stable evidence IDs"]
    H --> I["Score each root cause from independent sources"]
    I --> J{"At least 2 sources and score >= 3.5?"}
    J -->|Yes| K["Publish primary hypothesis"]
    J -->|No| L["Unresolved: request more evidence"]
    K --> M["TF-IDF retrieve runbooks with file citation"]
    L --> M
    M --> N["GUI evidence ledger + timeline + verification"]
    N --> O["Optional: SLM produces structured cited summary"]
```

**Kenapa source gate?** Satu event yang kelihatan menyakinkan belum cukup untuk mengklaim diagnosis. Jika metrik saja abnormal tanpa log/event yang mendukung, sistem tidak memaksa root cause. Deployment hanya konteks temporal, **tidak** menjadi bukti sebab-akibat.

## 3. Diagram trust boundary

```mermaid
flowchart TD
    U["Browser user (untrusted)"] --> API["FastAPI · local only"]
    API --> S["Synthetic data in RAM"]
    S --> E["Evidence & runbooks · read-only"]
    E --> LM["Optional local SLM · untrusted output"]
    LM --> V["JSON schema check + evidence ID allowlist"]
    V --> UI["Text-only rendering in browser"]
    E --> UI
    S -.-> X["No Kubernetes / cloud / action executor"]
```

- `LLM_BASE_URL` comes from local `.env`, not from untrusted API clients. Remote endpoints denied unless explicitly opted in.
- SLM receives bounded evidence and runbooks as **data**, with no tool interface. Its report may still contain inaccurate advice.
- UI uses `textContent`, not `innerHTML`, to display logs and model output.
- Sandbox incidents, labels, and credentials are never passed to any production connector, because there is no connector.
- Runbook filename derives only from a trusted local directory; search queries never choose file paths.

## 4. Data contracts

**Incident detail:**

```json
{
  "id": "uuid",
  "latest": {"metrics": {"memory_pct": 98}, "detection": {"is_anomaly": true}},
  "events": [{"reason": "OOMKilled", "message": "..."}],
  "logs": [{"level": "ERROR", "message": "..."}],
  "deployments": [],
  "timeline": [],
  "assessment": {
    "primary": {"key": "oomkill", "score": 8.1, "evidence_ids": ["metric:memory_pct", "event:0", "log:0"]},
    "hypotheses": [],
    "evidence": [],
    "runbook": [],
    "runbook_matches": [{"citation": "docs/runbooks/oomkill.md"}]
  }
}
```

This example is illustrative, not an exact response: scores vary with available evidence. `assessment.primary.confidence` is a legacy UI compatibility heuristic; **not a statistical probability**. Timestamps are UTC ISO strings; synthetic demo ticks every 5 seconds. Evidence IDs are stable **within one snapshot**, not guaranteed persistent across history windows.

## 5. Data stores and production boundary

| Store | Purpose | Persistence |
|---|---|---|
| `deque` in `TelemetryEngine` | In-memory incidents, metrics, event, app logs, deployments | Restart loses state |
| `/var/aiops/events.log` JSON Lines | Synthetic Kubernetes events + synthetic app logs | Named Docker volume |
| Prometheus TSDB | Time-series gauges | Named Docker volume |
| Loki | Log records tailed by Alloy | Named Docker volume |
| `docs/runbooks/*.md` | Offline local retrieval corpus | Immutable image files |

No Tempo traces, no live OpenTelemetry collector, no cross-service distributed incident correlation, no persistent event-sourcing DB. Those are future milestones, not claimed features.

## 6. Reading order

1. [Beginner guide](BEGINNER_GUIDE.md) — simple analogies.
2. [Code walkthrough](CODE_WALKTHROUGH.md) — which Python function calls what.
3. [Stress benchmark](BENCHMARK_V04.md) — challenge dataset and limitations.
4. [Security model](SECURITY.md) — what is and is not safe.
5. [README](../README.md) — setup and API.
