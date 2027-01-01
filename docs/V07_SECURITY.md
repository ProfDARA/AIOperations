# V0.7 security & operational boundaries

## Scope, identity and action authority

**No real authorization:** the local demo has no login, roles, or verified operator identity. Clicking `Approve dry-run` is just recording an *unverified-local-demo-operator* acknowledgment. Never present that record as an approved production change.

**No real executor:** the copilot deliberately has no `execute` endpoint, no arbitrary commands, no imported Kubernetes/cloud SDK, no shell/subprocess, no network requests, no external logs. Step codes are hardcoded descriptions; `proposed_change` means a human might review that idea later, not that anything was changed.

**No real privacy guarantees:** reasons are saved in a local SQLite file when configured. They are bounded in length but are *not* secrets redacted. Never paste passwords, tokens, customer records, PII, production tickets or private credentials. Docker volumes persist until explicitly removed (`docker compose down -v` deletes the demo volumes).

## Gates (defense in depth for a toy lab)

1. API accepts V0.6 allowlisted synthetic groups; no free-form service, command, URL, image, or script input.
2. Every step is assigned by a fixed internal action allowlist.
3. Proposals require a topology hypothesis with evidence from at least two observed services.
4. Unresolved RCA → **diagnostics only**.
5. P0/security/integrity risk → **diagnostics only**, even with corroborated evidence.
6. Approval requires ACK, reason, and extra risk acknowledgment for P0. This is not RBAC.
7. SHA-256 evidence digest is checked on read/approval/simulation. New signals, priority, impact, root candidate, feedback or resolution → stale plan.
8. Terminal plans cannot be approved or simulated again. No hidden retry-to-production path.
9. Mock failure injection skips later steps and never claims rollback or successful recovery.
10. Local docs/UI render untrusted values via text-only DOM; Markdown report exports scrub and bound variable text.

## Threats that still exist

- The entire UI and HTTP API remain **unauthenticated**. Docker binds to `127.0.0.1` only. Anyone who can access the bound local API can fabricate demo operator acknowledgments or alter synthetic telemetry.
- The SHA-256 digest detects changes against a local state snapshot, but it is **not a signature**, identity proof, tamper-evident ledger or secure event provenance. SQLite records can be changed by a host user with file access.
- The code has **no CSRF protection**, request-rate limits, tenant isolation or service-level RBAC. It must not be exposed even on an internal network in this state.
- The plan generator trusts synthetic lab input schemas and internal read-only runbook results; it does not verify causal truth, real blast radius, business impact or runbook correctness.
- For higher realism, use isolated test containers only after a separate threat model, credentials split, mature change control, fail-closed auth and security review. Do not bolt production credentials onto this demo.
- There has been no penetration test or complete Docker end-to-end test in the authoring environment.

[Architecture](V07_ARCHITECTURE.md) · [API](V07_API.md) · [README](../README.md)
