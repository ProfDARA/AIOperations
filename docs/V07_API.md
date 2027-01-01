# V0.7 HTTP API reference (synthetic-only)

Base URL: `http://127.0.0.1:8000`. Never expose this API to the internet. All endpoints below are **unauthenticated local-demo operations**. They do not read live clusters or execute runbooks.

## Quick-start, step by step

```bash
# 1. Generate synthetic correlated signals via the existing simulator.
curl -fsS -X POST http://127.0.0.1:8000/api/v06/demo/database_cascade

# 2. Copy the first group ID from the response, or inspect the queue.
curl -fsS http://127.0.0.1:8000/api/v06/queue

# 3. Replace the literal GROUP_ID with the UUID shown above.
GROUP_ID='REPLACE_WITH_SYNTHETIC_GROUP_UUID'
curl -fsS -X POST "http://127.0.0.1:8000/api/v07/groups/$GROUP_ID/plans"

# 4. Copy plan_id from the previous response.
PLAN_ID='REPLACE_WITH_PLAN_UUID'

# 5. Human acknowledgement first: existing V0.6 API.
curl -fsS -X POST "http://127.0.0.1:8000/api/v06/groups/$GROUP_ID/ack" \
  -H 'Content-Type: application/json' \
  -d '{"reason":"Reviewed the fictional alert and current incident context"}'

# 6. Approve *dry-run only*. Use risk_acknowledged=true if group is P0.
curl -fsS -X POST "http://127.0.0.1:8000/api/v07/plans/$PLAN_ID/approve" \
  -H 'Content-Type: application/json' \
  -d '{"reason":"Approved synthetic validation; no live actions", "risk_acknowledged":true}'

# 7. Run a deterministic simulation. It performs ZERO shell/cloud operations.
curl -fsS -X POST "http://127.0.0.1:8000/api/v07/plans/$PLAN_ID/simulate" \
  -H 'Content-Type: application/json' \
  -d '{"fail_step":"step-2"}'

# 8. Download an evidence-backed postmortem draft.
curl -fsS "http://127.0.0.1:8000/api/v07/groups/$GROUP_ID/postmortem.md" \
  -o synthetic-postmortem.md
```

For a success-only simulation, send `{"fail_step": null}`. The schema deliberately does not accept arbitrary commands or executor parameters.

## Endpoints

| Method | Path | Output | Side effect |
|---|---|---|---|
| GET | `/api/v07/policy` | Safety guardrails | None |
| GET | `/api/v07/stats` | Counts per plan status | Lazy invalidation of stale plans |
| GET | `/api/v07/audit?limit=30` | Local demo audit history | None |
| GET | `/api/v07/plans?group_id=...` | Most recent plans | Lazy invalidation of stale plans |
| GET | `/api/v07/plans/{plan_id}` | Plan, evidence digest, steps | Lazy invalidation of stale plans |
| POST | `/api/v07/groups/{group_id}/plans` | New draft plan | Local SQLite/heap record |
| POST | `/api/v07/plans/{plan_id}/approve` | `approved` plan | Local audit/plan status only |
| POST | `/api/v07/plans/{plan_id}/simulate` | Step results | Local audit/plan status only |
| GET | `/api/v07/groups/{group_id}/postmortem.md` | Markdown download draft | Lazy invalidation of stale plans |
| GET | `/metrics` | Adds `aiops_v07_plans{status}` | Prometheus text only |

## Request bodies

Approve:

```json
{"reason":"Read and reviewed evidence; approving sandbox-only dry-run", "risk_acknowledged":false}
```

`reason` is 10–300 characters. `risk_acknowledged` is a strict boolean. Approval is refused if the incident was not ACKed, its evidence changed, or it was resolved. For P0, `risk_acknowledged=true` must be set; this does not remove the diagnostic-only restriction.

Simulate:

```json
{"fail_step":"step-2"}
```

A `fail_step` must match one of the plan's allowlisted step IDs. The response describes statuses `simulated_ok`, `injected_failure`, and `skipped_after_injected_failure`. It does **not** report a real remediation or rollback.

## HTTP errors

- **404** unknown synthetic incident or plan.
- **409** invalid lifecycle transition, stale digest, missing ACK, missing P0 acknowledgment, resolved group, or capacity exceeded.
- **422** invalid field values, unexpected JSON keys, malformed type, reason too short, nonexistent failure-step ID.

## Example plan fragment (illustrative)

```json
{
  "id":"<UUID>",
  "group_id":"<UUID>",
  "status":"draft",
  "scope":"diagnostics_only",
  "evidence_digest":"<SHA-256>",
  "steps":[
    {"id":"step-1", "action":"scope", "kind":"read_only", "title":"Validate alert scope", "evidence_ids":["signal:1"]}
  ],
  "approval":null,
  "simulation":null,
  "notice":"Sandbox plan only. No authenticated identity, production approval or executable remediation."
}
```

For full actual JSON, consult the auto-generated local Swagger UI at `/docs`. Never copy incident data or approval reasons from a confidential real system into the lab.

[Code/architecture](V07_ARCHITECTURE.md) · [Tutorial](V07_TUTORIAL.md) · [Security](V07_SECURITY.md)
