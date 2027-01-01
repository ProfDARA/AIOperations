# 🔐 Security boundary — Restuaji AIOps V0.4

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

## Rules before live telemetry is ever connected

Use dedicated read-only service accounts; never fetch secrets or dump environment variables; enforce tenant and namespace boundaries; redact tokens and PII; cap retention and access logging; audit incident evidence ingestion; sanitize logs before retrieval; require explicit human approval for any production mutation. Do not reuse synthetic scoring thresholds as production policy.

[Architecture](ARCHITECTURE.md) · [README](../README.md)
