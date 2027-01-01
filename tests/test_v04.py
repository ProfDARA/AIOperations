"""New v0.4 regressions: evidence provenance, retrieval, SLM, and robustness."""
import json
import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.engine import TelemetryEngine
from app.main import create_app
from app.rca import investigate
from app.retrieval import RunbookIndex
from app.slm import fallback, is_allowed_endpoint, parse_slm_response, summarize
from scripts.benchmark_v04 import make_case, run_stress


@pytest.mark.parametrize("scenario,expected", [
    ("external_secret", "external_secret_store"),
    ("oomkill", "oomkill"),
    ("crashloop", "crashloop"),
    ("network_timeout", "upstream_timeout"),
])
def test_engine_fuses_four_sources(scenario, expected):
    engine = TelemetryEngine()
    response = engine.inject(scenario)
    incident = engine.get_incident(response["incident_id"])
    report = incident["assessment"]
    assert report["primary"]["key"] == expected
    assert len(report["primary"]["sources"]) >= 2
    assert incident["events"] and incident["logs"]
    assert incident["timeline"]
    ids = {record["id"] for record in report["evidence"]}
    assert set(report["primary"]["evidence_ids"]).issubset(ids)
    assert report["runbook_matches"]
    assert all(m["citation"].startswith("docs/runbooks/") for m in report["runbook_matches"])
    assert "scenario" not in json.dumps(report).lower()


def test_metric_only_is_unresolved_instead_of_guessing():
    report = investigate({"memory_pct": 99.0}, [], {"is_anomaly": True, "rules": []})
    assert report["primary"]["key"] == "unresolved"
    assert report["primary"]["confidence"] < .5


def test_no_events_but_logs_plus_metrics_still_detect():
    report = investigate({"memory_pct": 98.0}, [], {"is_anomaly": True, "rules": []},
                         logs=[{"message": "Out of memory: heap exhausted", "level": "ERROR"}])
    assert report["primary"]["key"] == "oomkill"
    assert {"log", "metric"} == set(report["primary"]["sources"])


def test_missing_metrics_can_use_logs_and_events():
    report = investigate({}, [{"reason": "BackOff", "message": "Restarting failed container"}],
                         {"is_anomaly": False, "rules": []},
                         logs=[{"message": "Startup failed: config missing"}])
    assert report["primary"]["key"] == "crashloop"


def test_deployment_marker_never_becomes_causal_source():
    report = investigate({"memory_pct": 99}, [], {"is_anomaly": True, "rules": []},
                         deployments=[{"version": "1.7", "action": "deploy"}])
    assert report["primary"]["key"] == "unresolved"
    assert any(e["source"] == "deployment" for e in report["evidence"])


def test_offline_retrieval_and_path_boundaries():
    index = RunbookIndex()
    hits = index.search("OOMKilled memory limit exceeded heap exhausted", top_k=3)
    assert hits[0]["key"] == "oomkill"
    assert hits[0]["citation"] == "docs/runbooks/oomkill.md"
    assert all(hit["steps"] for hit in hits)
    assert index.search("") == []


@pytest.mark.parametrize("url,allowed", [
    ("http://127.0.0.1:1234/v1", True),
    ("http://host.docker.internal:1234/v1", True),
    ("https://localhost/v1", True),
    ("https://evil.example.com/v1", False),
    ("http://127.0.0.1.attacker.tld/v1", False),
    ("file:///tmp/x", False),
    ("http://user:pass@localhost:1234/v1", False),
    ("http://localhost:1234/v1/chat/completions", False),
])
def test_llm_endpoint_default_local_only(url, allowed):
    assert is_allowed_endpoint(url) is allowed


def test_slm_rejects_fabricated_evidence_ids():
    good = json.dumps({"summary": "Memory pressure observed", "uncertainty": "Needs verification",
                       "verification": "Check memory limit", "evidence_ids": ["metric:memory_pct"]})
    assert parse_slm_response(good, {"metric:memory_pct"})["mode"] == "local_slm"
    with pytest.raises(ValueError, match="invented"):
        parse_slm_response(good.replace("metric:memory_pct", "fake:123"), {"metric:memory_pct"})
    with pytest.raises(ValueError):
        parse_slm_response("This is not JSON", set())


def test_summary_unavailable_endpoint_is_safe_fallback():
    engine = TelemetryEngine()
    incident_id = engine.inject("oomkill")["incident_id"]
    incident = engine.get_incident(incident_id)
    result = asyncio.run(summarize(incident, "https://untrusted.example/v1", "model"))
    assert result["mode"] == "endpoint_blocked_fallback"
    assert result["evidence_ids"]


def test_api_exposes_four_sources_and_runbook_search():
    with TestClient(create_app(TelemetryEngine(), start_loop=False)) as client:
        new_id = client.post("/api/demo/oomkill").json()["incident_id"]
        payload = client.get(f"/api/incidents/{new_id}").json()
        assert all(key in payload for key in ("events", "logs", "deployments", "timeline"))
        assert payload["assessment"]["hypotheses"]
        assert client.get("/api/runbooks/search?q=OOMKilled").json()["results"]
        assert client.get("/api/runbooks/search?q=").status_code == 422
        response = client.post(f"/api/incidents/{new_id}/summarize").json()
        assert response["mode"] == "deterministic_fallback"
        assert "uncertainty" in response
        assert "evidence_ids" in response


def test_benchmark_is_reproducible_and_tracks_abstention():
    a = run_stress(seed=2026, repeats=2)
    b = run_stress(seed=2026, repeats=2)
    for key in ("legacy_top1_overall", "v04_top1_overall", "unknown_abstention_rate", "per_condition"):
        assert a[key] == b[key]
    assert a["known_cases"] == 64
    assert a["unknown_cases"] == 16
    assert a["per_condition"]["event_and_log_missing"]["v04_abstention_rate"] == 1
    assert a["unknown_abstention_rate"] == 1
