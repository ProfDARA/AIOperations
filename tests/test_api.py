from fastapi.testclient import TestClient
from app.engine import TelemetryEngine
from app.main import create_app


def test_complete_api_flow(tmp_path):
    engine = TelemetryEngine(log_file=str(tmp_path / "events.log"))
    with TestClient(create_app(engine, start_loop=False)) as client:
        assert client.get("/healthz").json()["ok"] is True
        assert "aiops_demo_cpu_pct" in client.get("/metrics").text
        assert client.get("/").status_code == 200
        assert "application/json" in client.get("/api/overview").headers["content-type"]
        assert client.post("/api/demo/unknown").status_code == 404
        response = client.post("/api/demo/external_secret")
        assert response.status_code == 200
        incident_id = response.json()["incident_id"]
        incident = client.get(f"/api/incidents/{incident_id}").json()
        assert incident["assessment"]["primary"]["key"] == "external_secret_store"
        assert incident["events"][0]["reason"] == "UpdateFailed"
        assert client.get("/api/incidents").json()[0]["id"] == incident_id
        summary = client.post(f"/api/incidents/{incident_id}/summarize").json()
        assert summary["mode"] == "deterministic_fallback"
        assert client.get("/api/incidents/not-found").status_code == 404
    assert "UpdateFailed" in (tmp_path / "events.log").read_text()
