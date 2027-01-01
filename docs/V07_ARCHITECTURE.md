# V0.7 Architecture — Evidence-Locked Response Copilot

## Why add this layer?

V0.6 can correlate noisy synthetic alerts into incident groups, prioritize impact, and emit unconfirmed topology-based RCA hypotheses. V0.7 adds a **reviewable decision trail** between investigation and action. It deliberately does not execute actions; it generates plan artifacts and simulates an operator workflow.

## End-to-end flow

```mermaid
flowchart TD
    A["Synthetic V0.6 signals"] --> B["Correlation and dedup"]
    B --> C["Priority P0–P4 + root hypothesis"]
    C --> D["Copilot.prepare: freeze evidence digest"]
    D --> E{"Two service signals support RCA?"}
    E -->|No| F["Read-only diagnostics"]
    E -->|Yes| G{"P0, security or data-integrity risk?"}
    G -->|Yes| F
    G -->|No| H["Diagnostics + non-executable change proposal"]
    F --> I["Draft plan"]
    H --> I
    I --> J{"Operator ACK and demo approval?"}
    J -->|No| K["Remain draft"]
    J -->|Yes| L{"Evidence digest still current?"}
    L -->|No| M["Stale → replan"]
    L -->|Yes| N["Approved demo plan"]
    N --> O["Pure dry-run simulator"]
    O --> P{"Injected failure?"}
    P -->|Yes| Q["Record failure and skip remaining steps"]
    P -->|No| R["Record mock step completion"]
    Q --> S["SQLite audit + Markdown postmortem draft"]
    R --> S
```

## State machine

```mermaid
stateDiagram-v2
    [*] --> draft: prepare active group
    draft --> approved: ACK + reason + P0 risk acknowledgment when required
    draft --> stale: evidence / priority / state change
    approved --> stale: evidence / priority / state change
    approved --> simulated: dry-run succeeds
    approved --> simulation_failed: inject synthetic failure
    stale --> [*]
    simulated --> [*]
    simulation_failed --> [*]
```

Terminated plans cannot be reapproved or rerun. A new `prepare()` creates a new plan ID/digest. There is no `execute` state. During plan mutation, the **same RLock as the V0.6 correlation engine** protects both evidence retrieval and state changes.

## Digest / consistency semantics

`evidence_digest(group)` serializes and SHA-256 hashes:

- UUID, active/resolved state, complete deduplicated signal snapshots (including firing counts/metrics and timestamps)
- Current root candidate and cited evidence IDs
- Effective/automatic P0–P4 and priority hard gate
- Business-impact context, operator priority override, feedback

The following intentionally do **not** invalidate: ACK, audit history, plan creation or export; ACK is checked directly before approval. Any incoming firing, updated severity, changed impact, resolution, changed RCA or root feedback invalidates a nonterminal plan. The digest is a **change detector**, not cryptographic evidence provenance or a digital signature.

## Action allowlist and safety

Every plan includes four fixed **read-only** descriptions: `scope`, `topology`, `runbook`, `validate`. With a multi-service root hypothesis and no P0/security/integrity gate, an additional action can be proposed from five fixed suggestion codes, such as `deployment_rollback_review`. These are **plain text review topics**; no action includes a shell command, execution endpoint, credentials or remote URL.

Unresolved RCA forces `diagnostics_only`. P0 also forces `diagnostics_only`, regardless of how persuasive the hypothesis appears. Approvals are labeled `unverified-local-demo-operator`. There is no real authentication, role enforcement, two-person approval, change-management integration, rollback, or external side effect.

Simulation is a deterministic loop over fixed plan steps. An optional `fail_step` sets an `injected_failure` result, skipping the rest. `rollback` explicitly says none was necessary or executed. Even simulated success says nothing about real service health.

## Component / storage view

```mermaid
flowchart LR
    Browser["Localhost browser"] --> API["FastAPI"]
    API --> Fabric["V0.6 CorrelationEngine"]
    Fabric --> Copilot["V0.7 CopilotEngine"]
    Copilot --> Guard["Evidence digest + policy gates"]
    Guard --> State["Plan lifecycle"]
    State --> Sim["Pure Python mock simulator"]
    State --> Sqlite["SQLite WAL: copilot_plans / copilot_audit"]
    Fabric --> Sqlite
    State --> Report["Markdown postmortem draft"]
    State --> Metrics["Constant-cardinality /metrics"]
    Metrics --> Prom["Prometheus"]
    Prom --> Grafana["Grafana"]
```

SQLite tables are created in the same file as the V0.6 ledger. CorrelationEngine owns the connection; CopilotEngine reuses it only under the correlation lock. The bounded UI exposes at most 100 plans from the 300-plan demo capacity. SQLite is not a tamper-evident audit store and credentials must never be placed in operator reasons.

## Code map

| File / function | Responsibility |
|---|---|
| `app/copilot.py::evidence_digest` | Stable checksum of risk-relevant incident state |
| `app/copilot.py::_steps` | Evidence gating and fixed action allowlist |
| `app/copilot.py::CopilotEngine.prepare` | Draft immutable-evidence plan |
| `app/copilot.py::_refresh` | Mark draft/approved plans stale if evidence changed |
| `app/copilot.py::approve` | Operator ACK/risk check and demo approval record |
| `app/copilot.py::simulate` | Synthetic step results and failure injection only |
| `app/copilot.py::postmortem` | Bounded structured Markdown postmortem draft |
| `app/main.py` `/api/v07/...` | HTTP schema + 404/409/422 boundaries |
| `app/static/v07.js` | Display-only safe DOM and local user controls |
| `scripts/benchmark_v07.py` | Twelve deterministic policy invariant scenarios |
| `tests/test_v07.py` | Safety, race, audit, recovery and API regression tests |

## Research honesty

V0.7 is a workflow/safety engineering milestone, **not an AI RCA benchmark improvement**. The 12-case scenario battery demonstrates expected policy behavior on author-written cases, not precision, recall, SLO gain, MTTR reduction, or remediation effectiveness. A meaningful future real-world evaluation needs independent annotated incident timelines, blinded causal labels, operational approval, and isolated infrastructure experiments.

[Beginner guide](V07_TUTORIAL.md) · [API](V07_API.md) · [Policy checks](V07_TESTS.md)
