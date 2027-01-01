"""V0.7 dry-run safety regression and API contract tests.

Fixtures create only synthetic signals; no network/Kubernetes credentials exist.
"""
import ast
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.copilot import CopilotConflict, CopilotEngine, evidence_digest
from app.correlation import CorrelationEngine
from app.engine import TelemetryEngine
from app.main import create_app

REASON = "Reviewed the synthetic event evidence and the action scope"
ROOT = Path(__file__).resolve().parents[1]


def signal(service="gateway", kind="upstream_timeout", *, key="v07-scenario", **kw):
    return {"service": service, "kind": kind, "correlation_key": key,
            "metrics": {"error_rate": 0.2, "latency_ms": 800}, **kw}


def make_engine(db_path=None):
    fabric = CorrelationEngine(clock=lambda: datetime(2026, 12, 31, tzinfo=timezone.utc), db_path=db_path)
    return fabric, CopilotEngine(fabric)


def isolated_group(fabric):
    return fabric.ingest(signal())["group"]


def cascade_group(fabric, *, p0=False):
    fabric.ingest(signal("database", "db_connection", security_impact=p0,
                         environment="production" if p0 else "sandbox",
                         affected_users_pct=90 if p0 else None))
    return fabric.ingest(signal("payments", "upstream_timeout"))["group"]


def test_new_plan_requires_active_incident():
    f, copilot = make_engine()
    with pytest.raises(KeyError):
        copilot.prepare("does-not-exist")
    g = isolated_group(f)
    f.resolve(g["id"], REASON)
    with pytest.raises(CopilotConflict, match="active"):
        copilot.prepare(g["id"])


def test_unresolved_rca_does_not_propose_changes():
    f, c = make_engine()
    g = isolated_group(f)
    plan = c.prepare(g["id"])
    assert plan["scope"] == "diagnostics_only"
    assert len(plan["steps"]) == 4
    assert all(s["kind"] == "read_only" for s in plan["steps"])
    assert all(s["evidence_ids"] == ["signal:1"] for s in plan["steps"])
    assert plan["blockers"]


def test_correlated_evidence_can_propose_but_not_execute():
    f, c = make_engine()
    g = cascade_group(f)
    assert g["root_candidate"]["status"] == "hypothesis"
    plan = c.prepare(g["id"])
    assert plan["scope"] == "diagnostics_and_proposal"
    assert plan["steps"][-1]["kind"] == "proposed_change"
    assert set(plan["steps"][-1]["evidence_ids"]) == {"signal:1", "signal:2"}
    assert plan["notice"].startswith("Sandbox plan")


def test_p0_safety_gate_disallows_changes_even_with_hypothesis():
    f, c = make_engine()
    g = cascade_group(f, p0=True)
    assert g["priority"]["level"] == "P0"
    plan = c.prepare(g["id"])
    assert plan["scope"] == "diagnostics_only"
    assert all(s["kind"] == "read_only" for s in plan["steps"])
    assert any("P0" in block for block in plan["blockers"])


def test_security_risk_override_disables_changes():
    f, c = make_engine()
    g = cascade_group(f)
    f.impact(g["id"], {"security_impact": True})
    plan = c.prepare(g["id"])
    assert plan["scope"] == "diagnostics_only"


def test_explicit_ack_and_p0_risk_acknowledgement_required():
    f, c = make_engine()
    g = cascade_group(f, p0=True)
    p = c.prepare(g["id"])
    with pytest.raises(CopilotConflict, match="Acknowledge"):
        c.approve(p["id"], reason=REASON, risk_acknowledged=True)
    f.acknowledge(g["id"], REASON)
    with pytest.raises(CopilotConflict, match="P0"):
        c.approve(p["id"], reason=REASON)
    approved = c.approve(p["id"], reason=REASON, risk_acknowledged=True)
    assert approved["status"] == "approved"
    assert approved["approval"]["identity"] == "unverified-local-demo-operator"
    assert approved["scope"] == "diagnostics_only"


def test_approval_requires_reason_and_strict_bool():
    f, c = make_engine()
    g = isolated_group(f)
    p = c.prepare(g["id"])
    f.acknowledge(g["id"], REASON)
    with pytest.raises(ValueError, match="10–300"):
        c.approve(p["id"], reason="ok")
    with pytest.raises(ValueError, match="boolean"):
        c.approve(p["id"], reason=REASON, risk_acknowledged=1)
    assert c.get(p["id"])["status"] == "draft"


def test_approval_does_not_modify_priority_or_group_signals():
    f, c = make_engine()
    g = isolated_group(f)
    pid = c.prepare(g["id"])["id"]
    before = f.get(g["id"])
    f.acknowledge(g["id"], REASON)
    c.approve(pid, reason=REASON)
    after = f.get(g["id"])
    assert before["signals"] == after["signals"]
    assert before["priority"] == after["priority"]


def test_simulation_is_pure_dry_run_and_terminal():
    f, c = make_engine()
    g = cascade_group(f)
    pid = c.prepare(g["id"])["id"]
    f.acknowledge(g["id"], REASON)
    c.approve(pid, reason=REASON)
    before = f.get(g["id"])
    simulated = c.simulate(pid)
    assert simulated["status"] == "simulated"
    assert simulated["simulation"]["mode"] == "pure_dry_run"
    assert all("No infrastructure changes" in row["effect"] for row in simulated["simulation"]["events"])
    assert f.get(g["id"]) == before
    with pytest.raises(CopilotConflict):
        c.simulate(pid)


def test_injected_failure_skips_later_actions_no_rollback_claim():
    f, c = make_engine()
    g = cascade_group(f)
    pid = c.prepare(g["id"])["id"]
    f.acknowledge(g["id"], REASON)
    c.approve(pid, reason=REASON)
    r = c.simulate(pid, fail_step="step-2")
    statuses = [x["outcome"] for x in r["simulation"]["events"]]
    assert statuses == ["simulated_ok", "injected_failure", "skipped_after_injected_failure",
                        "skipped_after_injected_failure", "skipped_after_injected_failure"]
    assert "no rollback executed" in r["simulation"]["rollback"]
    assert r["status"] == "simulation_failed"


def test_invalid_injection_step_does_not_consume_approved_plan():
    f, c = make_engine()
    g = isolated_group(f)
    pid = c.prepare(g["id"])["id"]
    f.acknowledge(g["id"], REASON)
    c.approve(pid, reason=REASON)
    with pytest.raises(ValueError, match="step"):
        c.simulate(pid, fail_step="step-999")
    assert c.get(pid)["status"] == "approved"


def test_stale_after_new_telemetry_rejects_old_approval():
    f, c = make_engine()
    g = isolated_group(f)
    p = c.prepare(g["id"])
    f.acknowledge(g["id"], REASON)
    c.approve(p["id"], reason=REASON)
    f.ingest(signal())  # Deduplicated metrics/firing count still change evidence.
    with pytest.raises(CopilotConflict, match="stale"):
        c.simulate(p["id"])
    assert c.get(p["id"])["status"] == "stale"
    assert c.get(p["id"])["approval"] is None
    assert "plan_stale" in [row["action"] for row in c.audit()]


def test_stale_when_impact_or_state_changes():
    f, c = make_engine()
    g = isolated_group(f)
    p1 = c.prepare(g["id"])
    f.impact(g["id"], {"affected_users_pct": 65})
    assert c.get(p1["id"])["status"] == "stale"
    p2 = c.prepare(g["id"])
    f.resolve(g["id"], REASON)
    assert c.get(p2["id"])["status"] == "stale"
    assert c.stats()["by_status"]["stale"] == 2


def test_ack_does_not_change_evidence_digest():
    f, c = make_engine()
    g = isolated_group(f)
    d = evidence_digest(g)
    f.acknowledge(g["id"], REASON)
    assert evidence_digest(f.get(g["id"])) == d


def test_cannot_approve_approved_or_stale_twice():
    f, c = make_engine()
    g = isolated_group(f)
    pid = c.prepare(g["id"])["id"]
    f.acknowledge(g["id"], REASON)
    c.approve(pid, reason=REASON)
    with pytest.raises(CopilotConflict, match="approved"):
        c.approve(pid, reason=REASON)
    f.ingest(signal())
    with pytest.raises(CopilotConflict, match="stale"):
        c.approve(pid, reason=REASON)


def test_audit_and_prometheus_bounded_status_labels():
    f, c = make_engine()
    g = isolated_group(f)
    p = c.prepare(g["id"])
    metrics = c.prometheus().decode()
    assert 'aiops_v07_plans{status="draft"} 1.0' in metrics
    assert g["id"] not in metrics
    assert p["id"] not in metrics
    assert c.audit()[-1]["action"] == "plan_created"
    with pytest.raises(ValueError):
        c.audit(0)


def test_postmortem_is_honest_and_evidence_linked():
    f, c = make_engine()
    g = cascade_group(f)
    p = c.prepare(g["id"])
    report = c.postmortem(g["id"])
    assert "DRAFT" in report
    assert "signal:1" in report and "signal:2" in report
    assert "causal proof" in report
    assert p["id"] in report
    assert "not independently verified" in report
    assert "Affected users and MTTR require actual measured data" in report


def test_markdown_export_escapes_untrusted_reason_and_is_bounded():
    f, c = make_engine()
    g = isolated_group(f)
    p = c.prepare(g["id"])
    f.acknowledge(g["id"], REASON)
    c.approve(p["id"], reason="Review [here](javascript:alert(1)) and <script>okay</script>")
    report = c.postmortem(g["id"])
    assert "<script>" not in report
    assert "[here]" not in report


def test_copilot_sqlite_recovers_plan_and_audit(tmp_path):
    path = str(tmp_path / "incident.sqlite")
    f, c = make_engine(path)
    g = isolated_group(f)
    pid = c.prepare(g["id"])["id"]
    f.acknowledge(g["id"], REASON)
    c.approve(pid, reason=REASON)
    assert c.get(pid)["status"] == "approved"
    f.db.db.close()
    second_f, second_c = make_engine(path)
    assert second_f.get(g["id"]) is not None
    assert second_c.get(pid)["status"] == "approved"
    assert second_c.simulate(pid)["status"] == "simulated"
    second_f.db.db.close()
    third_f, third_c = make_engine(path)
    assert third_c.get(pid)["status"] == "simulated"
    assert any(a["action"] == "simulation_finished" for a in third_c.audit())
    third_f.db.db.close()


def test_concurrent_prepares_are_unique_and_no_cross_group_mix():
    f, c = make_engine()
    g = isolated_group(f)
    with ThreadPoolExecutor(max_workers=8) as pool:
        plans = list(pool.map(lambda _: c.prepare(g["id"]), range(30)))
    assert len({p["id"] for p in plans}) == 30
    assert all(p["group_id"] == g["id"] for p in plans)


def test_api_full_lifecycle_and_content_type(tmp_path):
    fabric = CorrelationEngine(db_path=str(tmp_path / "api.sqlite"))
    api = create_app(engine=TelemetryEngine(log_file=str(tmp_path / "sim.log")), fabric=fabric, start_loop=False)
    client = TestClient(api)
    g = client.post("/api/v06/signals", json=signal()).json()["group"]
    gid = g["id"]
    p = client.post(f"/api/v07/groups/{gid}/plans").json()
    assert p["status"] == "draft"
    assert client.get("/api/v07/plans", params={"group_id":gid}).json()[0]["id"] == p["id"]
    assert client.get("/api/v07/policy").json()["no_real_execution"]
    assert client.post(f"/api/v07/plans/{p['id']}/approve", json={"reason":REASON}).status_code == 409
    assert client.post(f"/api/v06/groups/{gid}/ack", json={"reason":REASON}).status_code == 200
    assert client.post(f"/api/v07/plans/{p['id']}/approve", json={"reason":REASON}).status_code == 200
    assert client.post(f"/api/v07/plans/{p['id']}/simulate", json={"fail_step":None}).status_code == 200
    response = client.get(f"/api/v07/groups/{gid}/postmortem.md")
    assert response.status_code == 200
    assert "text/markdown" in response.headers["content-type"]
    assert "attachment" in response.headers["content-disposition"]
    assert "DRAFT" in response.text
    assert client.get("/api/v07/stats").json()["by_status"]["simulated"] == 1
    assert "aiops_v07_plans" in client.get("/metrics").text
    fabric.db.db.close()


def test_api_rejects_malformed_body_and_conflicts(tmp_path):
    f = CorrelationEngine()
    client = TestClient(create_app(engine=TelemetryEngine(log_file=str(tmp_path / "log")), fabric=f, start_loop=False))
    g = client.post("/api/v06/signals", json=signal()).json()["group"]
    pid = client.post(f"/api/v07/groups/{g['id']}/plans").json()["id"]
    assert client.get("/api/v07/plans/no-such-plan").status_code == 404
    assert client.post("/api/v07/groups/no-group/plans").status_code == 404
    assert client.post(f"/api/v07/plans/{pid}/approve", json={"reason":"x"}).status_code == 422
    assert client.post(f"/api/v07/plans/{pid}/approve", json={"reason":REASON,"risk_acknowledged":1}).status_code == 422
    assert client.post(f"/api/v07/plans/{pid}/simulate", json={"fail_step":None}).status_code == 409
    assert client.post(f"/api/v07/plans/{pid}/simulate", json={"fail_step":"strange","extra":"no"}).status_code == 422
    assert client.get("/api/v07/groups/missing/postmortem.md").status_code == 404


def test_js_integration_and_code_safety_sanity():
    html = (ROOT/"app/static/index.html").read_text()
    js = (ROOT/"app/static/v07.js").read_text()
    assert "/static/v07.js" in html
    assert "aiops:group-selected" in js
    assert "textContent" in js
    assert "innerHTML" not in js
    ast.parse((ROOT/"app/copilot.py").read_text())
    module = (ROOT/"app/copilot.py").read_text()
    for dangerous in ("subprocess.", "os.system(", "os.popen(", "kubectl ", "paramiko", "requests.post("):
        assert dangerous not in module


def test_frozen_v07_policy_battery_matches_recomputed_report():
    from scripts.benchmark_v07 import run
    expected = json.loads((ROOT / "docs/benchmark-v07.json").read_text())
    actual = run()
    assert actual == expected
    assert actual["scenario_count"] == 12
    assert actual["passed"] == 12
    assert actual["failed"] == 0
    assert "not real-incident accuracy" in actual["caveat"]
