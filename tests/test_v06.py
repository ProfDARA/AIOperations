"""V0.6 verification: grouping, policy safety, storage, API and research reproducibility."""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.correlation import CorrelationEngine, SyntheticSignal, dependencies, possible_dependents
from app.demo_v06 import inject_scenario
from app.engine import TelemetryEngine
from app.main import create_app
from scripts.benchmark_v06 import run

REASON = "Reviewed evidence in the local synthetic lab"
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def timed():
    now = [datetime(2026, 1, 1, tzinfo=timezone.utc)]
    return CorrelationEngine(clock=lambda: now[0]), now


def sig(service="gateway", kind="upstream_timeout", trace="trace-demo", event=None, **extra):
    return {"service": service, "kind": kind, "correlation_key": trace,
            "event_id": event, **{"metrics": {"error_rate": .1, "latency_ms": 450}, **extra}}


def ingest(fabric, **kwargs):
    return fabric.ingest(sig(**kwargs))["group"]


def test_topology_contains_expected_dependencies_and_no_cycles():
    assert "database" in dependencies("frontend")
    assert "gateway" not in dependencies("payments")
    assert "frontend" in possible_dependents("database")
    assert "payments" not in dependencies("catalog")


def test_multi_service_cascade_one_group_with_unverified_hypothesis(timed):
    fabric, _ = timed
    rows = [ingest(fabric, service=svc, kind=kind) for svc, kind in
            (("database", "db_connection"), ("payments", "upstream_timeout"),
             ("gateway", "upstream_timeout"), ("frontend", "error_spike"))]
    assert len({row["id"] for row in rows}) == 1
    assert rows[-1]["root_candidate"]["status"] == "hypothesis"
    assert rows[-1]["root_candidate"]["service"] == "database"
    assert "causal proof" in rows[-1]["root_candidate"]["reason"]
    assert len(rows[-1]["root_candidate"]["evidence_ids"]) == 4


def test_sibling_alerts_with_same_trace_are_not_merged(timed):
    fabric, _ = timed
    p = ingest(fabric, service="payments", kind="pod_unready")
    c = ingest(fabric, service="catalog", kind="cpu_high")
    assert p["id"] != c["id"]
    assert fabric.stats()["active_groups"] == 2


def test_repeated_firings_are_deduplicated_but_counted(timed):
    fabric, _ = timed
    for _ in range(10):
        last = fabric.ingest(sig())
    assert last["deduplicated"]
    g = last["group"]
    assert g["total_firings"] == 10 and g["deduplicated_firings"] == 9
    assert len(g["signals"]) == 1 and g["signals"][0]["count"] == 10
    assert "aiops_v06_deduplicated_firings 9.0" in fabric.prometheus().decode()


def test_transport_retry_is_idempotent_not_duplicate(timed):
    fabric, _ = timed
    a = fabric.ingest(sig(event="same-event-111"))
    b = fabric.ingest(sig(event="same-event-111"))
    assert b["idempotent_replay"] and not b["deduplicated"]
    assert a["group"]["id"] == b["group"]["id"]
    assert fabric.stats()["raw_firings"] == 1


def test_no_correlation_key_stays_service_scoped(timed):
    fabric, _ = timed
    assert ingest(fabric, trace=None, service="gateway")["id"] != ingest(fabric, trace=None, service="payments")["id"]


def test_window_expires_even_if_acked_between_alerts(timed):
    fabric, clock = timed
    original = ingest(fabric)
    clock[0] += timedelta(seconds=119)
    fabric.acknowledge(original["id"], REASON)
    clock[0] += timedelta(seconds=2)
    newer = ingest(fabric)
    assert newer["id"] != original["id"]


def test_dedup_window_separate_from_correlation_window(timed):
    fabric, clock = timed
    a = ingest(fabric)
    clock[0] += timedelta(seconds=91)
    b = ingest(fabric)
    assert a["id"] == b["id"]
    assert len(b["signals"]) == 2
    assert b["deduplicated_firings"] == 0


def test_highest_urgency_wins_and_missing_impact_does_not_equal_zero(timed):
    fabric, _ = timed
    first = ingest(fabric, service="database", kind="db_connection", event="event-low-001")
    assert first["priority"]["needs_review"]
    second = ingest(fabric, service="payments", kind="error_spike", event="event-high-001",
                    environment="production", security_impact=True, affected_users_pct=90)
    assert second["priority"]["auto_level"] == "P0"
    assert second["priority"]["level"] == "P0"
    assert second["priority"]["hard_gate"]


def test_p0_cannot_be_snoozed_or_manual_downgraded(timed):
    fabric, _ = timed
    group = ingest(fabric, service="payments", kind="error_spike", environment="production", security_impact=True)
    with pytest.raises(ValueError, match="P0"):
        fabric.snooze(group["id"], 5, REASON)
    with pytest.raises(ValueError, match="P0"):
        fabric.override_priority(group["id"], "P4", REASON)
    assert fabric.get(group["id"])["priority"]["level"] == "P0"


def test_snoozed_p3_auto_unsnoozes_when_policy_escalates_p0(timed):
    fabric, _ = timed
    group = ingest(fabric)
    group_id = group["id"]
    assert fabric.snooze(group_id, 5, REASON)["snoozed_until"] is not None
    update = fabric.impact(group_id, {"environment": "production", "security_impact": True})
    assert update["priority"]["level"] == "P0"
    assert update["snoozed_until"] is None
    assert "p0_unsnoozed" in [a["action"] for a in update["audit"]]


def test_snooze_auto_expires_and_appears_in_audit(timed):
    fabric, clock = timed
    group = ingest(fabric)
    fabric.snooze(group["id"], 5, REASON)
    clock[0] += timedelta(minutes=6)
    update = fabric.get(group["id"])
    assert update["snoozed_until"] is None
    assert update["audit"][-1]["action"] == "snooze_expired"


def test_ack_resolve_prevents_merging_to_resolved_incident(timed):
    fabric, _ = timed
    group = ingest(fabric)
    assert fabric.acknowledge(group["id"], REASON)["acknowledged"]
    resolved = fabric.resolve(group["id"], REASON)
    assert resolved["state"] == "resolved"
    assert ingest(fabric)["id"] != group["id"]
    assert fabric.stats()["resolved_groups"] == 1


def test_manual_context_override_feedback_and_no_auto_execution(timed):
    fabric, _ = timed
    group = ingest(fabric)
    fabric.impact(group["id"], {"affected_users_pct": 95, "service_tier": "tier0"})
    override = fabric.override_priority(group["id"], "P1", REASON)
    assert override["priority"]["level"] == "P1"
    assert override["priority"]["auto_level"] != "P1" or override["priority"]["override"]
    fabric.clear_priority_override(group["id"], REASON)
    f = fabric.feedback(group["id"], "false_positive", None, REASON)
    assert f["feedback"]["outcome"] == "false_positive"
    assert f["priority"]["level"] == f["priority"]["auto_level"]
    assert all("remediation" not in e["action"] for e in f["audit"])


def test_invalid_fields_source_and_boolean_are_rejected():
    bad = [
        {**sig(), "source": "production"},
        {**sig(), "service": "real-internal-bank"},
        {**sig(), "kind": "shell_exec"},
        {**sig(), "unexpected": "x"},
        {**sig(), "correlation_key": "../etc/shadow"},
        {**sig(), "metrics": {"error_rate": 0.1, "secret": 123}},
        {**sig(), "affected_users_pct": True},
        {**sig(), "event_id": "a"},
    ]
    for item in bad:
        with pytest.raises(ValidationError):
            SyntheticSignal.model_validate(item)


def test_sqlite_recovery_preserves_groups_priority_feedback_idempotency(tmp_path):
    dbfile = str(tmp_path / "aiops-v06.sqlite")
    f1 = CorrelationEngine(db_path=dbfile)
    g = f1.ingest(sig(event="persisted-event-001"))["group"]
    f1.acknowledge(g["id"], REASON)
    f1.impact(g["id"], {"affected_users_pct": 65})
    f1.feedback(g["id"], "true_positive", "gateway", REASON)
    f2 = CorrelationEngine(db_path=dbfile)
    restored = f2.get(g["id"])
    assert restored["acknowledged"] and restored["feedback"]["root_service"] == "gateway"
    assert restored["impact_override"]["affected_users_pct"] == 65
    assert f2.ingest(sig(event="persisted-event-001"))["idempotent_replay"]
    assert restored["priority"] == f1.get(g["id"])["priority"]
    assert any(event["action"] == "feedback_recorded" for event in f2.ledger())


def test_recovery_resolved_is_not_reopened(tmp_path):
    dbfile = str(tmp_path / "data.sqlite")
    f1 = CorrelationEngine(db_path=dbfile)
    g = ingest(f1)
    f1.resolve(g["id"], REASON)
    f2 = CorrelationEngine(db_path=dbfile)
    assert f2.get(g["id"])["state"] == "resolved"
    assert ingest(f2)["id"] != g["id"]


def test_parallel_ingestion_atomic_and_bounded_counts(timed):
    fabric, _ = timed
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: fabric.ingest(sig()), range(50)))
    assert len({r["group"]["id"] for r in results}) == 1
    assert fabric.stats()["raw_firings"] == 50
    assert fabric.stats()["deduplicated_firings"] == 49
    assert len(fabric.get(results[0]["group"]["id"])["audit"]) <= 80


def test_protect_100_active_groups_from_silent_eviction(timed):
    fabric, _ = timed
    for i in range(100):
        fabric.ingest(sig(trace=f"trace-{i:04d}"))
    with pytest.raises(ValueError, match="capacity"):
        fabric.ingest(sig(trace="trace-0200"))
    assert len(fabric.queue(state="active")) == 100


def test_demo_bundle_invariants():
    fabric = CorrelationEngine()
    a = inject_scenario(fabric, "database_cascade")
    assert a["group_count"] == 1 and a["dedup_count"] == 8
    b = inject_scenario(fabric, "noisy_retries")
    assert b["dedup_count"] == 19
    c = inject_scenario(fabric, "independent_failures")
    assert c["group_count"] == 2
    d = inject_scenario(fabric, "high_impact")
    assert fabric.get(d["group_ids"][0])["priority"]["level"] == "P0"


@pytest.fixture()
def api():
    with TestClient(create_app(TelemetryEngine(seed=31), start_loop=False, fabric=CorrelationEngine())) as client:
        yield client


def test_v06_api_full_flow_and_openapi_works(api):
    assert api.get("/openapi.json").status_code == 200
    assert api.get("/api/v06/topology").json()["services"]["database"]["tier"] == "tier0"
    assert api.get("/api/v06/policy").json()["version"] == "0.6.0"
    r = api.post("/api/v06/demo/noisy_retries")
    assert r.status_code == 200
    group_id = r.json()["group_ids"][0]
    base = "/api/v06/groups/" + group_id
    assert api.get("/api/v06/queue").json()[0]["id"] == group_id
    assert api.post(base + "/ack", json={"reason": REASON}).status_code == 200
    assert api.post(base + "/snooze", json={"reason": REASON, "minutes": 5}).status_code == 200
    assert api.patch(base + "/impact", json={"affected_users_pct": 78}).status_code == 200
    assert api.post(base + "/priority/override", json={"level": "P1", "reason": REASON}).status_code == 200
    assert api.post(base + "/priority/clear", json={"reason": REASON}).status_code == 200
    assert api.post(base + "/resolve", json={"reason": REASON}).status_code == 200
    assert api.post(base + "/feedback", json={"reason": REASON, "outcome": "unknown"}).status_code == 200
    assert api.get(base).json()["feedback"]["outcome"] == "unknown"
    assert api.get("/api/v06/queue?state=resolved").json()[0]["id"] == group_id
    assert api.get("/api/v06/benchmark").json()["version"] == "0.6.0"
    assert b"aiops_v06_active_groups" in api.get("/metrics").content


def test_api_rejects_unsafe_requests_and_missing_ids(api):
    bad = api.post("/api/v06/signals", json={**sig(), "source": "huawei-production"})
    assert bad.status_code == 422
    assert api.post("/api/v06/demo/real-production").status_code == 404
    assert api.get("/api/v06/groups/missing").status_code == 404
    assert api.get("/api/v06/queue?state=broken").status_code == 422
    assert api.get("/api/v06/ledger?limit=101").status_code == 422
    assert api.post("/api/v06/groups/missing/ack", json={"reason": REASON}).status_code == 404
    assert api.post("/api/v06/signals", json={**sig(), "metrics": {"error_rate": 15}}).status_code == 422


def test_synthetic_benchmark_reproduction_and_document_integrity():
    frozen = json.loads((ROOT / "docs/benchmark-v06.json").read_text())
    assert run(seed=606, repeats=12) == frozen
    assert frozen["kind"] == "synthetic_development_benchmark"
    assert frozen["aggregate"]["v06_dependency_window"]["f1"] > frozen["aggregate"]["naive_trace_only"]["f1"]
    assert frozen["aggregate"]["v06_dependency_window"]["fn"] > 0  # Honest known failure
    assert (ROOT / "app/static/v06.js").is_file()
    assert "v06.js" in (ROOT / "app/static/index.html").read_text()
    assert "```mermaid" in (ROOT / "README.md").read_text()


def test_feedback_export_is_bounded_to_structured_fields_no_raw_notes(timed):
    fabric, _ = timed
    original = ingest(fabric)
    assert fabric.evaluation()["confirmed_root_top1_accuracy"] is None
    fabric.feedback(original["id"], "true_positive", "gateway", "Operator note should remain in audit")
    e = fabric.evaluation()
    assert e["sample_size"] == e["confirmed_root_count"] == 1
    assert e["confirmed_root_top1_accuracy"] == 0.0
    assert "Operator note" not in json.dumps(e)
    assert "reason" not in e["rows"][0]


def test_api_evaluation_endpoint_returns_null_before_labels(api):
    e = api.get("/api/v06/evaluation").json()
    assert e["sample_size"] == 0
    assert e["confirmed_root_top1_accuracy"] is None


def test_p0_is_latched_when_subsequent_duplicate_looks_healthy(timed):
    fabric, _ = timed
    critical = ingest(fabric, service="payments", kind="error_spike", environment="production",
                      security_impact=True, affected_users_pct=90)
    assert critical["priority"]["peak_auto_level"] == "P0"
    # New firing of same fingerprint appears less severe. It is not evidence
    # that customer impact was verified resolved, so peak P0 remains latched.
    cleared_metrics = fabric.ingest(sig(service="payments", kind="error_spike",
                                        environment="sandbox", security_impact=False,
                                        affected_users_pct=0, metrics={"error_rate": .001}))
    updated = cleared_metrics["group"]
    assert updated["id"] == critical["id"]
    assert updated["priority"]["current_auto_level"] != "P0"
    assert updated["priority"]["peak_auto_level"] == updated["priority"]["level"] == "P0"
    with pytest.raises(ValueError, match="P0"):
        fabric.snooze(updated["id"], 5, REASON)


def test_existing_low_override_cannot_erase_new_p0(timed):
    fabric, _ = timed
    low = ingest(fabric, service="gateway", kind="upstream_timeout")
    fabric.override_priority(low["id"], "P4", REASON)
    high = ingest(fabric, service="payments", kind="error_spike", environment="production",
                  security_impact=True)
    assert high["priority"]["auto_level"] == "P0"
    assert high["priority"]["level"] == "P0"
    assert high["priority"]["override"]["level"] == "P4"  # original decision retained for audit


def test_v06_returns_offline_runbooks_with_real_citations(timed):
    fabric, _ = timed
    g = ingest(fabric, service="gateway", kind="upstream_timeout")
    assert g["runbook_matches"]
    for match in g["runbook_matches"]:
        assert (ROOT / match["citation"]).exists()
        assert 0 <= match["score"] <= 1
        assert match["steps"]


def test_v06_static_dom_ids_match_script_references():
    import re
    html = (ROOT / "app/static/index.html").read_text(encoding="utf-8")
    js = (ROOT / "app/static/v06.js").read_text(encoding="utf-8")
    ids = set(re.findall(r'id="([a-zA-Z0-9]+)"', html))
    references = set(re.findall(r'\$\("([a-zA-Z0-9]+)"\)', js))
    assert references <= ids, f"Missing controls: {references - ids}"
    assert "textContent" in js  # no arbitrary backend HTML into UI


def test_absolute_episode_cap_prevents_infinite_trace_reuse(timed):
    fabric, clock = timed
    first = ingest(fabric)
    # Keep each alert 60s apart, safely within the *idle* 120s window.
    for _ in range(15):
        clock[0] += timedelta(seconds=60)
        last = ingest(fabric)
    assert last["id"] == first["id"]
    clock[0] += timedelta(seconds=60)
    newer = ingest(fabric)
    assert newer["id"] != first["id"]  # absolute 900s cap


def test_restart_keeps_latched_peak_urgency(tmp_path):
    db = str(tmp_path / "latched.sqlite")
    fabric = CorrelationEngine(db_path=db)
    a = fabric.ingest(sig(service="payments", kind="error_spike", environment="production",
                          security_impact=True, event="unique-event-alpha"))["group"]
    # Later firing looks less severe but should not clear peak P0.
    fabric.ingest(sig(service="payments", kind="error_spike", event="unique-event-beta"))
    assert CorrelationEngine(db_path=db).get(a["id"])["priority"]["auto_level"] == "P0"
