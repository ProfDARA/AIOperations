# Changelog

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
