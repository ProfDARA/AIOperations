# Changelog

## V0.7 — 2026-12-31

**New:** deterministic evidence-locked response planning; SHA-256 incident signature invalidation; acknowledge-before-approval; explicit P0 risk acknowledgment; diagnostic-only safety for unknown root, P0 or security/integrity issues; allowlisted non-executable review suggestions; terminal dry-run simulations with optional injected failure and skipped remaining steps; local SQLite-backed plans and audit; bounded Prometheus metrics; Markdown postmortem DRAFT; V0.7 console, API, flowchart/tutor/API/security docs, authored 12-case safety battery and dedicated regression suite.

**Preserved:** all V0.3–V0.6 APIs, synthetic telemetry simulator, priority engine, legacy RCA, local SLM/runbooks, V0.6 correlation/persistence/feedback, Docker observability stack.

**Limitations:** no live telemetry/executor, production credentials, authenticated approval, real rollback, recovery verification or independently validated RCA. V0.7 scenario battery measures designed safety invariants **not production accuracy**.

## V0.6 — 2026-12-31

**New:** independent local-only multi-service synthetic signal fabric (`app/correlation.py`, `app/demo_v06.py`), Pydantic allowlist validation, 120-second trace+dependency correlation, 90-second fingerprint dedup, retry idempotency, ranked cross-service topology hypotheses, highest-urgency group triage using existing V0.5 policy, P0 no-snooze and no-downgrade gate, human ACK/snooze/resolve/feedback, structured feedback evaluation API, SQLite WAL snapshots and audit recovery, constant-cardinality metrics, UI control console, policy JSON, scripted toy benchmark against naive trace grouping, reproducible frozen report, comprehensive docs and regression tests.

**Preserved:** V0.3–V0.5 simulator, ML detector, RCA, local runbooks/SLM integration, original priority endpoints, Docker observability stack.

**Limitations:** synthetic only, no production connector, no pager or remediation, no RBAC; author-built evaluation (not independently validated); missing trace IDs can still split true incident episodes.
# Changelog

## v0.5.0 — Explainable Priority Engine

- Added `app/priority.py`: deterministic 0–100 impact scoring, P0–P4, business context, missing-input warnings, safety gates.
- Added operator triage PATCH, human priority override and clear endpoints (reason required, audit changes in RAM).
- Added active/resolved incident lifecycle, priority-sorted triage queue, and explicit no-paging/no-remediation boundary.
- Added priority panels and controls to the GUI, plus two Prometheus metrics and Grafana panels.
- Added documented flowcharts and reproducible *policy examples* (not an accuracy benchmark).
- Added `tests/test_priority_v05.py` for scoring, hard gates, override persistence, invalid inputs, queue ordering and missing impact.
- Retained frozen V0.4 RCA stress results unchanged.


## v0.4.0 — Multi-source investigation

- Added synthetic application logs and rollout/deployment context to incidents.
- Added multi-source RCA scoring, ranked hypotheses and evidence ID provenance; insufficient independent evidence returns `unresolved`.
- Added local TF-IDF runbook index with `docs/runbooks/*.md` citations and read-only verification steps.
- Added validated JSON local SLM summaries and evidence ID allowlist; default-block nonlocal endpoints.
- Added `/api/runbooks/search` and frozen `/api/benchmark` routes.
- Updated GUI with evidence ledger, ranked hypotheses, runbook matches, incident timeline, and frozen development benchmark chart.
- Added eight perturbation stress suite, original V0.3 rule baseline, seed-controlled results, and expanded unit/API tests.
- Refreshed README, architecture, beginner guide, code walkthrough, research, safety and benchmark documentation.
- No live infrastructure connector, executor, credentials, or automated remediation.

## v0.3.0 — Documented demo baseline

- Synthetic incident simulator, Isolation Forest, single-primary event-driven rule RCA.
- FastAPI dashboard and Prometheus/Loki/Alloy/Grafana Compose stack.
- Optional local summarizer, unit tests and beginner documentation.
