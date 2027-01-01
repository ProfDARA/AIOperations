"""Safety and regression tests for explainable V0.5 triage policy."""
from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from app.engine import TelemetryEngine
from app.main import create_app
from app.priority import DEFAULT_CONTEXT, LEVELS, assess_priority, policy


NORMAL = {"error_rate": .001, "ready_pods": 5, "latency_ms": 90}
SEVERE = {"error_rate": .7, "ready_pods": 0, "latency_ms": 2000}


def context(**kwargs):
    return {**DEFAULT_CONTEXT, **kwargs}


def test_priority_policy_exposes_thresholds_no_actions():
    data = policy()
    assert data["version"] == "0.5.0"
    assert [item["level"] for item in data["thresholds"]] == list(LEVELS)
    assert all(data["response_target_minutes"][p] > 0 for p in LEVELS)


def test_missing_business_impact_never_assumed_zero_and_no_certain_risk_claim():
    result = assess_priority(NORMAL, context(), {"is_anomaly": False})
    assert "context.affected_users_pct" in result["missing_inputs"]
    assert result["needs_review"] is True
    assert not any(s["code"] == "affected_users" for s in result["signals"])
    assert result["level"] in LEVELS
    assert "not a" in result["note"].lower() or "not an" in result["note"].lower()


def test_blast_radius_increases_priority_even_for_same_technical_metrics():
    low = assess_priority(SEVERE, context(environment="production", affected_users_pct=0))
    high = assess_priority(SEVERE, context(environment="production", affected_users_pct=100))
    assert high["score"] > low["score"]
    assert LEVELS.index(high["auto_level"]) <= LEVELS.index(low["auto_level"])


def test_high_urgency_not_downgraded_because_rca_is_unresolved():
    ctx = context(environment="production", service_tier="tier0", affected_users_pct=70)
    unresolved = {"primary": {"key": "unresolved", "confidence": .25}}
    diagnosed = {"primary": {"key": "oomkill", "confidence": .95}}
    a = assess_priority(SEVERE, ctx, {"is_anomaly": False}, unresolved)
    b = assess_priority(SEVERE, ctx, {"is_anomaly": False}, diagnosed)
    assert a["level"] == b["level"] == "P0"
    assert a["diagnosis_unresolved"] is True
    assert a["needs_review"] is True
    assert b["diagnosis_unresolved"] is False


def test_operator_security_or_integrity_guardrails():
    for field in ("security_impact", "data_integrity_risk"):
        prod = assess_priority(NORMAL, context(environment="production", **{field: True}))
        staging = assess_priority(NORMAL, context(environment="staging", **{field: True}))
        assert prod["level"] == "P0"
        assert staging["level"] in ("P0", "P1")
        assert prod["hard_gate"]
        assert any(signal["code"] == "hard_gate" for signal in prod["signals"])


def test_critical_production_customer_outage_guardrail():
    value = assess_priority({"error_rate": .26, "ready_pods": 5, "latency_ms": 100},
                            context(environment="production", service_tier="tier0",
                                    affected_users_pct=60))
    assert value["level"] == "P0"
    assert "Critical production" in value["hard_gate"]


def test_minimal_unknown_metrics_are_marked_unknown_not_interpreted_as_healthy():
    result = assess_priority({}, context())
    assert set(result["missing_inputs"]) == {
        "metrics.error_rate", "metrics.ready_pods", "metrics.latency_ms",
        "context.affected_users_pct",
    }
    assert result["needs_review"]


def test_priority_scores_bounded_and_all_signals_traced():
    result = assess_priority(SEVERE,
                             context(environment="production", service_tier="tier0",
                                     affected_users_pct=100, duration_minutes=10080),
                             {"is_anomaly": True})
    assert result["score"] == 100
    assert result["level"] == "P0"
    assert all("source" in s and "reason" in s for s in result["signals"])


@pytest.fixture()
def client():
    engine = TelemetryEngine(seed=11, window_ticks=3)
    app = create_app(engine, start_loop=False)
    with TestClient(app) as c:
        yield c, engine


def inject(client, scenario="oomkill"):
    response = client.post(f"/api/demo/{scenario}")
    assert response.status_code == 200
    return response.json()["incident_id"]


def test_endpoints_patch_partial_context_and_return_explainable_priority(client):
    c, _ = client
    incident_id = inject(c)
    url = f"/api/incidents/{incident_id}"
    initial = c.get(url).json()
    assert initial["priority"]["level"] in LEVELS
    assert initial["triage_context"]["affected_users_pct"] is None
    out = c.patch(url + "/triage", json={"environment": "production", "service_tier": "tier0",
                                           "affected_users_pct": 80, "duration_minutes": 90})
    assert out.status_code == 200
    incident = out.json()
    assert incident["priority"]["level"] == "P1"  # 76.8 points; P0 starts at 80.
    assert incident["priority"]["auto_level"] == "P1"
    assert incident["triage_context"]["security_impact"] is False
    assert incident["triage_context"]["affected_users_pct"] == 80
    assert incident["priority"]["missing_inputs"] == []
    assert any(a["action"] == "triage_updated" for a in incident["priority_history"])
    assert c.get("/api/priority/policy").json()["version"] == "0.5.0"


def test_manual_override_audited_persists_through_ticks_then_clear(client):
    c, engine = client
    incident_id = inject(c, "crashloop")
    url = f"/api/incidents/{incident_id}"
    before = c.get(url).json()["priority"]["auto_level"]
    target = "P4" if before != "P4" else "P0"
    changed = c.post(url + "/priority/override", json={
        "level": target, "reason": "Demo operator confirms revised impact level"})
    assert changed.status_code == 200
    assert changed.json()["priority"]["level"] == target
    assert changed.json()["priority"]["auto_level"] == before
    assert changed.json()["priority"]["override"]["actor"] == "demo-operator"
    engine.tick()
    current = c.get(url).json()
    assert current["priority"]["level"] == target
    assert current["priority"]["auto_level"] == before
    cleared = c.post(url + "/priority/clear", json={"reason": "Returning to calculated severity for demo"})
    assert cleared.status_code == 200
    assert cleared.json()["priority"]["override"] is None
    assert cleared.json()["priority"]["level"] == cleared.json()["priority"]["auto_level"]
    actions = [entry["action"] for entry in cleared.json()["priority_history"]]
    assert "override_set" in actions and "override_cleared" in actions


def test_invalid_triage_raises_422_and_preserves_existing_state(client):
    c, _ = client
    incident_id = inject(c)
    url = f"/api/incidents/{incident_id}"
    original = c.get(url).json()["triage_context"]
    for invalid in ({"affected_users_pct": 101}, {"duration_minutes": -1},
                    {"service_tier": "superboss"}, {"surprise": True},
                    {"environment": None}, {"security_impact": None},
                    {"duration_minutes": True}, {}):
        resp = c.patch(url + "/triage", json=invalid)
        assert resp.status_code == 422, (invalid, resp.json())
    assert c.get(url).json()["triage_context"] == original
    for bad in ({"level": "P9", "reason": "Long enough reason"},
                {"level": "P0", "reason": "too short"},
                {"level": "P0", "reason": "x" * 301}):
        assert c.post(url + "/priority/override", json=bad).status_code == 422
    assert c.post(url + "/priority/clear", json={"reason": "short"}).status_code == 422
    assert c.get(url).json()["priority"]["override"] is None
    assert c.patch("/api/incidents/not-a-real-id/triage", json={"service_tier": "tier1"}).status_code == 404


def test_prioritization_queue_and_resolved_state_are_not_confused(client):
    c, engine = client
    old_id = inject(c, "network_timeout")
    c.patch(f"/api/incidents/{old_id}/triage", json={"environment": "production", "security_impact": True})
    assert c.get(f"/api/incidents/{old_id}").json()["priority"]["level"] == "P0"
    new_id = inject(c, "external_secret")
    queue = c.get("/api/triage/queue").json()
    assert [row["id"] for row in queue[:2]] == [new_id, old_id]  # active > resolved
    assert queue[0]["state"] == "active" and queue[1]["state"] == "resolved"
    assert len(c.get("/api/triage/queue?state=active").json()) == 1
    assert len(c.get("/api/triage/queue?state=resolved").json()) == 1
    assert c.get("/api/triage/queue?state=bad").status_code == 422
    assert b"aiops_demo_priority_severity" in engine.metrics()
    assert b"aiops_demo_priority_score" in engine.metrics()
    c.post("/api/demo/healthy")
    assert c.get("/api/triage/queue?state=active").json() == []
    assert c.get(f"/api/incidents/{new_id}").json()["state"] == "resolved"
    assert 'aiops_demo_priority_severity 0.0' in engine.metrics().decode()


def test_no_unbounded_priority_audit_log(client):
    c, _ = client
    incident_id = inject(c)
    url = f"/api/incidents/{incident_id}"
    for i in range(46):
        assert c.patch(url + "/triage", json={"duration_minutes": i}).status_code == 200
    assert len(c.get(url).json()["priority_history"]) <= 40


def test_temporary_unknown_context_is_restorable(client):
    c, _ = client
    incident_id = inject(c)
    url = f"/api/incidents/{incident_id}"
    c.patch(url + "/triage", json={"affected_users_pct": 42})
    cleared = c.patch(url + "/triage", json={"affected_users_pct": None})
    assert cleared.status_code == 200
    assert "context.affected_users_pct" in cleared.json()["priority"]["missing_inputs"]


def test_priority_examples_are_reproducible_and_explicitly_not_accuracy():
    import json
    from pathlib import Path
    from scripts.priority_examples import run_examples

    root = Path(__file__).resolve().parents[1]
    artifact = json.loads((root / "docs/priority-v05-examples.json").read_text(encoding="utf-8"))
    assert artifact == run_examples()
    assert artifact["kind"] == "illustrative_policy_fixtures_not_accuracy_benchmark"
    assert len(artifact["cases"]) == 5
    assert {c["priority"]["level"] for c in artifact["cases"]} == {"P0", "P2", "P4"}


def test_ui_and_grafana_show_priority_features(client):
    import json
    from pathlib import Path

    c, _ = client
    assert c.get("/").status_code == 200
    html = c.get("/").text
    for element in ("priorityLevel", "triageForm", "overrideForm", "overrideClear", "prioritySignals"):
        assert f'id="{element}"' in html
    root = Path(__file__).resolve().parents[1]
    js = (root / "app/static/app.js").read_text()
    assert "/api/triage/queue" in js
    assert "/priority/override" in js
    dashboard = json.loads((root / "observability/grafana/dashboards/aiops-overview.json").read_text())
    expressions = [target["expr"] for panel in dashboard["panels"] for target in panel["targets"]]
    assert "aiops_demo_priority_score" in expressions
    assert "aiops_demo_priority_severity" in expressions


def test_resolved_history_is_sorted_by_severity_without_paging(client):
    c, _ = client
    a = inject(c, "oomkill")
    c.post(f"/api/incidents/{a}/priority/override",
           json={"level": "P4", "reason": "Demo resolved intentionally minor issue"})
    b = inject(c, "network_timeout")
    c.post(f"/api/incidents/{b}/priority/override",
           json={"level": "P0", "reason": "Demo resolved intentionally major impact"})
    c.post("/api/demo/healthy")
    rows = c.get("/api/triage/queue?state=resolved").json()
    assert [row["id"] for row in rows[:2]] == [b, a]
    assert all(row["state"] == "resolved" for row in rows)


def test_expiring_incident_marks_resolved_automatically(client):
    c, engine = client
    incident_id = inject(c, "crashloop")
    for _ in range(engine.window_ticks + 1):
        engine.tick()
    assert c.get(f"/api/incidents/{incident_id}").json()["state"] == "resolved"
    assert c.get("/api/triage/queue?state=active").json() == []
    assert c.get("/api/overview").json()["active_priority"] is None


def test_override_keeps_auto_level_and_uses_effective_response_target(client):
    c, _ = client
    incident_id = inject(c, "oomkill")
    url = f"/api/incidents/{incident_id}"
    response = c.post(url + "/priority/override", json={
        "level": "P0", "reason": "Simulated total outage confirmed by incident commander"}).json()
    assert response["priority"]["level"] == "P0"
    assert response["priority"]["response_target_minutes"] == 5
    assert response["priority"]["auto_level"] != "P0"
