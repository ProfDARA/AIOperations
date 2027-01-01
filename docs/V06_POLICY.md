# V0.6 Correlation and Safety Policy — technical specification

> Source of truth: [`../app/policy_v06.json`](../app/policy_v06.json) and [`../app/correlation.py`](../app/correlation.py). Code comments explain *why* rules exist. No internet or cloud source is accessed.

## Conditions for a merge

A non-replayed alert joins an active group if all are true:

1. Its `correlation_key` equals the group's key **and** at least one service in the group is the same service / direct or transitive ancestor / dependent of the new service, **or**, if no correlation key, same `(service, kind)`.
2. Elapsed time since the **last actual signal** in that group is at most **120 seconds**. Human ACK does not extend the window.
3. The candidate group is not `resolved`.
4. The group episode is at most **900 seconds (15 minutes)** old, even if new alerts keep arriving. This absolute cap protects against a perpetually reused trace ID.

For duplicate collapse, an `(service, kind)` fingerprint must repeat within **90 seconds** of the signal's last firing in its group. On collapse, increment `count` and `deduplicated_firings`, and refresh the latest metrics. **Do not** create a new evidence ID.

`event_id` enforces **idempotency**: a client retry reusing the same event ID does not create an additional firing. It does not count toward `deduplicated_firings`. IDs are remembered for 1,000 entries, including across restart (within store retention).

## Graph and blast radius

```mermaid
flowchart TD
  FRONT[frontend] --> GW[gateway]
  GW --> PAY[payments]
  GW --> CAT[catalog]
  PAY --> DB[database]
  CAT --> DB
```

Arrows mean *depends on*. A failure in `database` **might** affect `payments`, `catalog`, `gateway` and `frontend`. The UI reports **observed** services and **possible downstream** services separately. No inferred percentage of affected users is produced.

Read-only offline runbooks are retrieved by TF-IDF with citations; retrieval scores indicate lexical match, **not diagnosis confidence**.

Root candidate logic counts downstream **observations** for each observed upstream node. A single-service alert is `unresolved`. Ties in graph coverage are `unresolved`. Any winning candidate is marked `hypothesis` with evidence IDs, not 'confirmed'. A shared `correlation_key` is a grouping hint, not causal proof.

## Priority

Uses the existing `assess_priority` from `app/priority.py`: per-firing error rate, ready pods, latency, operator-declared business context and security risks. Missing values remain missing. The group takes the **most urgent individual** priority, never an average that could hide a P0. Its **peak auto-priority is latched until resolution**; an apparently healthy subsequent firing cannot silently downgrade an open P0. This is a **heuristic**, not a calibrated probability or contractual SLA.

- **P0 auto-level cannot be manually downgraded** in V0.6. A stale lower-priority override is ignored if telemetry escalates to P0.
- **P0 cannot be snoozed**. If context escalation upgrades a snoozed group to P0, the snooze is canceled and audited.
- Snooze duration accepted only **5–60 minutes** and will expire on the next API request; it does not autonomously page an operator.
- Resolve prevents merging later alerts into the closed episode. ACK keeps the group active and makes no external call.
- Manual impact editing is recorded in audit, and does not mutate underlying observed metrics.
- Manual confirmed root and TP/FP labels are feedback to reviewers, not a model training trigger.

## Capacity and persistence

- Up to **100** groups in RAM. When full, only a resolved group can be evicted; otherwise ingest raises an error instead of silently discarding open incidents.
- SQLite WAL uses parameterized SQL; group snapshots, audit event, and new idempotency key commit together. On start, the 100 most recent snapshots and up to 1,000 idempotency keys are reloaded.
- Local ledger retention: **5,000 events**, **1,000 event IDs**. No authentication, no tamper proofing, no streaming to production.
- No promise of processing arbitrary delayed/out-of-order event time: server timestamps each synthetic event when received. This avoids accepting forged client event times in this demo.

## Observability

The V0.6 metrics are constant-cardinality gauges available on the **existing** `GET /metrics` endpoint:

- `aiops_v06_active_groups`
- `aiops_v06_raw_firings`
- `aiops_v06_deduplicated_firings`
- `aiops_v06_unique_signals`
- `aiops_v06_p0_active`

Do not treat raw-firing gauge as a monotonic counter when the retention window evicts old groups. Prometheus labels contain **no usernames, service IDs, event IDs or arbitrary strings**.

## Unsolved cases

- Missing correlation IDs split multi-service episodes. Benchmark confirms this (false negatives).
- Graph dependencies are statically declared; no discovery service or distributed traces are connected.
- Co-occurrence may reflect common symptoms, not causality. Expert review is required.
- Policy weights and windows are educational defaults, not empirically tuned to production traffic.

See [benchmark](V06_BENCHMARK.md), [API](V06_API.md), [tutorial](V06_TUTORIAL.md).
