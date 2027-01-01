# 🏗️ Arsitektur & Flowchart V0.5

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
        Priority["Priority Engine P0–P4"]
        HumanContext["Human impact context + override"]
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
    Generator --> Priority
    Detect --> Priority
    Evidence -.->|diagnostic uncertainty| Priority
    HumanContext --> Priority --> API
    API -.-> SLM
    Generator -->|/metrics| Prom --> Graf
    Generator -->|JSONL| Alloy --> Loki --> Graf
```

**Kunci:** detektor menjawab *ada yang aneh?*; RCA menjawab *dugaan penyebab?*; **priority engine menjawab *seberapa mendesak dampaknya?***; runbook menjawab *apa yang harus diperiksa manusia?*; SLM hanya mengubah temuan menjadi teks. RCA belum yakin **tidak menurunkan** prioritas.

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
    M --> PRIORITY["assess_priority metrics + operator business context"]
    PRIORITY --> GATES{"P0 safety gate / score threshold?"}
    GATES --> OVERRIDE["Optional human override + audit"]
    OVERRIDE --> N["GUI evidence ledger + priority queue + timeline"]
    N --> O["Optional: SLM produces structured cited summary"]
```

**Kenapa source gate?** Satu event yang kelihatan menyakinkan belum cukup untuk mengklaim diagnosis. Jika metrik saja abnormal tanpa log/event yang mendukung, sistem tidak memaksa root cause. Deployment hanya konteks temporal, **tidak** menjadi bukti sebab-akibat.

## 3. Diagram trust boundary

```mermaid
flowchart TD
    U["Browser user (untrusted)"] --> API["FastAPI · local only"]
    API --> S["Synthetic data in RAM"]
    S --> E["Evidence & runbooks · read-only"]
    U --> P["Triage context/override · unauthenticated local-only"]
    P --> S
    E --> LM["Optional local SLM · untrusted output"]
    LM --> V["JSON schema check + evidence ID allowlist"]
    V --> UI["Text-only rendering in browser"]
    E --> UI
    S -.-> X["No Kubernetes / cloud / action executor"]
```

- `production` inside the triage panel is only a **what-if environment label**, not a connector. Human updates have no RBAC in the demo; keep API localhost only.
- Operator overrides are logged in an in-memory bounded audit list, not an immutable compliance log.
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
  "triage_context": {"environment":"sandbox","service_tier":"tier2","affected_users_pct":null,"duration_minutes":0,"security_impact":false,"data_integrity_risk":false},
  "priority": {"policy_version":"0.5.0","level":"P3","auto_level":"P3","score":25,"needs_review":true,"missing_inputs":["context.affected_users_pct"],"override":null},
  "priority_history": [],
  "state": "active",
  "assessment": {
    "primary": {"key": "oomkill", "score": 8.1, "evidence_ids": ["metric:memory_pct", "event:0", "log:0"]},
    "hypotheses": [],
    "evidence": [],
    "runbook": [],
    "runbook_matches": [{"citation": "docs/runbooks/oomkill.md"}]
  }
}
```

This example is illustrative, not an exact response: scores vary with available evidence and business context.
See [Priority Engine policy and full example](PRIORITY_ENGINE.md). `assessment.primary.confidence` is a legacy UI compatibility heuristic; **not a statistical probability**. Timestamps are UTC ISO strings; synthetic demo ticks every 5 seconds. Evidence IDs are stable **within one snapshot**, not guaranteed persistent across history windows.

## 5. Data stores and production boundary

| Store | Purpose | Persistence |
|---|---|---|
| `deque` in `TelemetryEngine` | In-memory incidents, priority audit, metrics, event, app logs, deployments | Restart loses state |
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

---

## V0.6 addition: separate multi-service signal fabric (2026-12-31)

V0.6 **does not remove** the V0.5 single-scenario simulator. It is an independent FastAPI component (`CorrelationEngine`) with a different responsibility: **group repeated alert firings into incident episodes**. The older RCA pipeline still uses events/logs/metrics/deployments and the local SLM. The new topology hypothesis never claims the graph alone proves root cause.

```mermaid
flowchart TD
  B["Browser V0.6 panel"] --> API["FastAPI /api/v06"]
  API --> DEMO["demo_v06.py / synthetic bundles"]
  DEMO --> VAL["Pydantic SyntheticSignal validation"]
  VAL --> ID["event_id idempotency key"]
  ID --> GROUP["Correlation key + 120s window + service topology"]
  GROUP --> DUP["90s dedup by service/kind"]
  DUP --> RCA["Topology root HYPOTHESIS or unresolved"]
  RCA --> TRIAGE["Existing priority.assess_priority()"]
  TRIAGE --> SAFE["Max urgency, P0 guardrails"]
  SAFE --> SQLITE["SQLite WAL snapshots and event ledger"]
  SAFE --> GUI["Queue and operator buttons"]
  GUI --> ACTION["ACK / Snooze / Resolve / Feedback"]
  ACTION --> SQLITE
  SAFE --> METRICS["Prometheus /metrics"]
  METRICS --> GRAFANA["Grafana"]
```

### V0.6 storage and trust boundaries

`main.create_app` creates `CorrelationEngine(db_path=AIOPS_V06_DB)` once per process. Docker starts Uvicorn with `--workers 1`. The engine holds a `threading.RLock` for atomic updates to in-memory groups and the SQLite connection. SQLite uses WAL mode and parameterized SQL. Each mutation writes a current group snapshot plus an audit row; key-based transport idempotency is stored in the same transaction. On restart it restores bounded groups/keys. No shell execution, cloud CLI, Docker socket or production credentials are available. The API is not authenticated and **must stay localhost-only**.

A P0 safeguard is checked both at snooze and recalculation. Manual overrides preserve the calculated `auto_level`, and cannot reduce an automatically computed P0. Human feedback is exported as compact structured rows with no free-form notes and no automatic retraining.

Read [V0.6 tutorial](V06_TUTORIAL.md), [exact rule specification](V06_POLICY.md), [API reference](V06_API.md), [evaluation](V06_BENCHMARK.md).

---

## V0.7 addendum — safe Response Copilot

V0.7 adds a **separate** deterministic plan state machine to the V0.6 synthetic correlation fabric. Its SHA-256 evidence fingerprint blocks stale approvals when signals, impact, priority, incident state or RCA change; ACK is checked at approval. Root uncertainty and P0/security/integrity risks force diagnostic-only plans. No arbitrary command execution is possible. See [full V0.7 flowchart and state diagram](V07_ARCHITECTURE.md), [API](V07_API.md) and [security](V07_SECURITY.md).
