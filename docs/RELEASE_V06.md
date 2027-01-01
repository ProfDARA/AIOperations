# Release verification — Restuaji AIOps V0.6

**Build date:** 2026-12-31. **Release type:** local-first synthetic engineering lab, **not** production software.

## Included

- Preserved existing V0.3–V0.5 modules: Isolation Forest, multi-source evidence-backed RCA, TF-IDF runbooks, optional local SLM, P0–P4 impact scoring, synthetic observability stack.
- New V0.6 module: synthetic 5-service correlation graph, 120-second idle window / 900-second maximum episode, 90-second dedup, retry idempotency, topology root hypotheses, offline runbook matches.
- P0 safe controls: automatic peak priority latch, P0 no snooze/downgrade, snooze auto-expiry, human ACK/resolve and feedback audit.
- SQLite WAL recovery, local structured feedback export, additional Prometheus metrics + Grafana widgets, complete API and GUI integration.
- Reproducible synthetic benchmark artifact and dedicated regression tests.

## Validation performed

- Python automated tests: **84 passed**, with no observed failures on the final source tree.
- Python syntax: `python -m compileall -q app scripts tests`.
- Frontend scripts: `node --check app/static/app.js` and `node --check app/static/v06.js`.
- YAML and JSON syntax parsed; documentation links covered by tests.
- Synthetic pairing benchmark: **204 alert firings** (seed 606/repeats 12), pairwise F1 **0.8871 baseline** / **0.9910 V0.6**, false negative pairs still **12**.
- API: FastAPI TestClient confirms OpenAPI schema, request/response behavior, input rejection, lifecycle and metrics.
- SQLite: restart, idempotency, feedback, severity recovery tested with a temporary real SQLite file.

## Not tested / not claimed

- Docker Compose **end-to-end deployment** was not executed in the build environment because Docker was unavailable. Re-run `docker compose config && docker compose up -d --build` on a machine with Docker.
- No real Kubernetes or cloud data, no SRE team pilot, no externally labeled incident corpus, no security penetration test, no full UI browser automation, and no production reliability claims.
- No network exposure, pagers, credential integration or automated remediation.

## Recommended verification on your own machine

```bash
cp .env.example .env
# Set a new GRAFANA_ADMIN_PASSWORD
python -m pip install -r requirements-dev.txt
python -m pytest -q
docker compose config
docker compose up -d --build
curl -fsS http://127.0.0.1:8000/healthz
curl -fsS http://127.0.0.1:8000/api/v06/policy
curl -fsS -X POST http://127.0.0.1:8000/api/v06/demo/database_cascade
curl -fsS http://127.0.0.1:8000/api/v06/queue
```

See [README](../README.md) and [V0.6 policy](V06_POLICY.md).
