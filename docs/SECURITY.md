# 🔐 Security boundary — Restuaji AIOps V0.5

**Scope:** local demonstration only. API intentionally has no authentication and is bound to `127.0.0.1` in Docker Compose. **Never expose to a public address.**

## Threat model

| Hazard | Mitigation now | Remaining risk |
|---|---|---|
| Log prompt injection | Evidence is untrusted; system prompt says to ignore instructions; evidence IDs validated | LLM text may still be wrong or contain unsafe advice |
| Fabricated citations | Unknown evidence IDs cause deterministic fallback | Valid ID does not mean claim actually follows from evidence |
| LLM data exfiltration | No remote endpoint by default; local host allowlist | `LLM_ALLOW_REMOTE=1` opts into potential data transfer; not suitable for private logs |
| Remote modification of infrastructure | No cloud/K8s credentials, no tool calls, no remediation executor | Do not assume this extends to future versions |
| Cross-site scripting in GUI | Dynamic log/LLM strings rendered via `textContent` | No security audit/pentest performed |
| Runbook path traversal | Search only indexes startup-time `docs/runbooks/*.md` | Edited runbook files remain trusted local inputs |
| Lab API exposed | Compose ports bind localhost | Local processes/users can still access the unprotected API |
| Unauthorized priority edits | Pydantic schema validation + localhost-only API; required override reason | **No authentication/RBAC**; any local caller can alter triage |
| Spoofed business impact/security flags | Declared separately from measured metrics; audit history | No verification of operator identity, false P0 possible |
| Misleading low score with unknown impact | `missing_inputs` + `needs_review` flags; null stays unknown | Numeric score is only partial; cannot safely replace on-call policy |
| Audit integrity/persistence | Bounded in-RAM change history | Lost on restart, not tamper-evident |

## Rules before live telemetry is ever connected

Use dedicated read-only service accounts; never fetch secrets or dump environment variables; enforce tenant and namespace boundaries; redact tokens and PII; cap retention and access logging; audit incident evidence ingestion; sanitize logs before retrieval; require explicit human approval for any production mutation. Do not reuse synthetic scoring thresholds as production policy. Prior to genuine paging, require an authenticated operator, per-service policy, tamper-evident audit storage, reviewed human overrides, time-window aggregation, incident de-duplication, and SLO burn-rate validation.

[Architecture](ARCHITECTURE.md) · [README](../README.md)

---

## V0.6 threat model updates

The V0.6 endpoints (`/api/v06`) remain **localhost-only by Docker binding**, with no authentication. They accept allowlisted synthetic services, kinds, key formats and numeric metrics; extraneous fields are rejected by Pydantic. No real data connector, shell, kubectl, Docker socket, deployment executor, remote webhook, or paging integration is provided. The `production` environment string is a **what-if risk context**, never actual production access.

SQLite stores operator decision reasons and synthetic observations in a named local volume. Protect the host, disk, volume backups and database from unauthorized local users. This ledger is **not** cryptographically tamper-evident. Do not store secrets/PII in decision reasons. For a network-accessible deployment, add authentication/RBAC, per-service tenancy, request quotas, telemetry validation, secret redaction, structured provenance, TLS, audit signing, and backups before adding live integrations.

Safety invariants: automatically determined P0 cannot be downgraded by manual override; P0 is unsnoozable; P0 escalation cancels an existing snooze; correlated-group priority is max individual urgency. Topology hypotheses are always unconfirmed. `GET /api/v06/evaluation` excludes free-form audit notes. Developer/research metrics are not calibrated production guarantees.

See [policy spec](V06_POLICY.md) and [V0.6 API reference](V06_API.md).

---

## V0.7 addendum

Response plans are **evidence-locked synthetic demonstrations**, never production change requests. Demo approvals are unauthenticated. The static action allowlist cannot execute commands; P0/security/integrity signals force read-only diagnostics; stale plans cannot be reused. SQLite audit is not tamper-evident. See [V0.7 threat model](V07_SECURITY.md).
