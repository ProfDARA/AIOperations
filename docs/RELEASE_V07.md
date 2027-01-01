# Release verification — Restuaji AIOps V0.7

**Build date:** 2026-12-31. **Scope:** self-contained synthetic AIOps lab, not production automation.

## New capability

- Evidence-locked response plans over V0.6 correlation groups; every step names the observed signal IDs it is based on.
- Root-cause hypothesis must have at least two observed services to permit a non-executable mitigation **review proposal**. P0/security/data-integrity risks are diagnostic-only.
- Draft → approved → simulated/simulation_failed lifecycle with explicit ACK, approval reason and extra P0 risk acknowledgment.
- Stale-plan invalidation using a stable SHA-256 checksum on evidence, severity, RCA, impact and incident state. New evidence or resolution prevents the previous plan from being simulated.
- Fixed action allowlist, pure mock simulation with failure injection, skipped subsequent steps and explicit "no rollback executed" marker.
- SQLite persistence for plans and local audit; legacy V0.6 SQLite WAL remains functional.
- Bounded `/metrics` series for plan status, API endpoints, independent V0.7 dashboard panel, downloadable evidence-based Markdown DRAFT postmortem.
- README, two flowcharts, state diagram, beginner tutorial, line-commented/docstring source, architecture, API and security reference.

## Verification performed

- All old V0.3–V0.6 regression tests were run alongside the new V0.7 tests. **108/108 pytest checks passed**, including 24 V0.7 tests.
- `python -m scripts.benchmark_v07 --output docs/benchmark-v07.json`: **12/12 synthetic policy invariant checks passed**. This is **not** RCA accuracy or recovery performance.
- Python syntax checked with `compileall`; HTML/JS integration checked in tests; JavaScript files checked with `node --check`.
- YAML compose/observability syntax and JSON files parsed.
- App API tested with FastAPI TestClient: plan creation, ACK, approval, dry-run, Markdown download, metrics, rejection of malformed data.
- SQLite restart recovery tests and a concurrent 30-plan creation test passed.
- Release archive unpacked and test suite rerun from the extracted source.

## Not verified / not claimed

- Docker Compose containers **were not booted** in this environment because Docker was not available.
- Real Kubernetes/cloud credentials, production telemetry, external network execution, pager alerts or automated remediation **do not exist** in this project.
- No authenticated operators/RBAC, review signing, tamper-evident audit, CSRF protection or pentest.
- No production-backed incident corpus, independent evaluation, demonstrated root-cause accuracy, real MTTR gains or recovery verification.

## Local smoke commands

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m scripts.benchmark_v07 --output /tmp/restuaji-v07-report.json
cp .env.example .env
# Set GRAFANA_ADMIN_PASSWORD in .env
docker compose config
docker compose up -d --build
curl -fsS http://127.0.0.1:8000/healthz
curl -fsS http://127.0.0.1:8000/api/v07/policy
curl -fsS -X POST http://127.0.0.1:8000/api/v06/demo/database_cascade
```

[Beginner walkthrough](V07_TUTORIAL.md) · [API](V07_API.md) · [Security](V07_SECURITY.md) · [Research caveats](V07_TESTS.md)
