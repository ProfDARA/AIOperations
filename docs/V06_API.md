# V0.6 Local API — curl reference

All endpoints are bound to localhost by default. The API is **unauthenticated** and operates **only on synthetic lab data**. Never expose these endpoints on a public network.

## Read-only

| Endpoint | Purpose |
|---|---|
| `GET /api/v06/policy` | Current grouping/dedup windows, topology and limitations |
| `GET /api/v06/topology` | Fictional service dependencies |
| `GET /api/v06/stats` | Retained groups, firing counts, dedup |
| `GET /api/v06/queue?state=active` | Priority-sorted active groups; `state=resolved` or `all` |
| `GET /api/v06/groups/{id}` | Evidence IDs, root hypothesis, priority, audit, lifecycle |
| `GET /api/v06/ledger?limit=30` | Audit ledger; cap 100 rows per request |
| `GET /api/v06/evaluation` | Structured self-reported feedback labels (no raw notes) |
| `GET /api/v06/benchmark` | Frozen reproducible toy evaluation JSON |
| `GET /metrics` | V0.5 + V0.6 constant-cardinality Prometheus metrics |

## Create synthetic incidents

```bash
curl -X POST http://127.0.0.1:8000/api/v06/demo/noisy_retries
```

For one allowed firing only:

```bash
curl -X POST http://127.0.0.1:8000/api/v06/signals \
  -H 'Content-Type: application/json' \
  -d '{"source":"synthetic", "service":"payments", "kind":"upstream_timeout", "correlation_key":"lab-123", "event_id":"event-lab-123", "metrics":{"error_rate":0.23,"latency_ms":1200},"affected_users_pct":null}'
```

`service` in `frontend|gateway|payments|catalog|database`; `kind` in `cpu_high|error_spike|upstream_timeout|pod_unready|db_connection`; source must be `synthetic`. The API rejects unknown fields, invalid percentages, remote URLs, arbitrary strings and unsupported signal kinds.

## Human decisions

Substitute `{id}` below with a returned group UUID. **Every reason must have 10–300 characters**.

```bash
# ACK (no real page, alert or messaging)
curl -X POST http://127.0.0.1:8000/api/v06/groups/{id}/ack \
  -H 'Content-Type: application/json' -d '{"reason":"Reviewed demo logs and timeline"}'

# Snooze (5–60 min, P0 rejected)
curl -X POST http://127.0.0.1:8000/api/v06/groups/{id}/snooze \
  -H 'Content-Type: application/json' -d '{"minutes":5,"reason":"Investigating noisy retry traffic"}'

# Operator impact context (not measured customer impact)
curl -X PATCH http://127.0.0.1:8000/api/v06/groups/{id}/impact \
  -H 'Content-Type: application/json' -d '{"affected_users_pct":65}'

# Explainable manual priority override (P0 auto-level cannot be downgraded)
curl -X POST http://127.0.0.1:8000/api/v06/groups/{id}/priority/override \
  -H 'Content-Type: application/json' -d '{"level":"P1","reason":"Operator confirms high urgency"}'

# Clear override
curl -X POST http://127.0.0.1:8000/api/v06/groups/{id}/priority/clear \
  -H 'Content-Type: application/json' -d '{"reason":"Restore calculated demo priority"}'

# Resolve, retains audit/feedback state
curl -X POST http://127.0.0.1:8000/api/v06/groups/{id}/resolve \
  -H 'Content-Type: application/json' -d '{"reason":"Verified synthetic issue is closed"}'

# Research feedback, allowed even after resolution
curl -X POST http://127.0.0.1:8000/api/v06/groups/{id}/feedback \
  -H 'Content-Type: application/json' -d '{"outcome":"true_positive","root_service":"database","reason":"Human reviewed synthetic trace"}'
```

`root_service` may be `null` if unresolved. An independent confirmation is not implied simply because a value was entered. `GET /api/v06/evaluation` shows `confirmed_root_top1_accuracy: null` until a true-positive label with root service is available.

## Error responses

`404` for unknown group/scenario; `422` for bad input, forbidden P0 snooze/downgrade, or invalid reason; `409` when the 100-open-group capacity is exhausted. The API should not be exposed to adversarial loads. This is not a production incident-management endpoint.

Other references: [policy](V06_POLICY.md), [tutorial](V06_TUTORIAL.md), [security](SECURITY.md), [benchmark](V06_BENCHMARK.md).
