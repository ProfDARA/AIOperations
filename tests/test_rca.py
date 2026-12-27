import pytest
from app.engine import TelemetryEngine
from app.rca import investigate


@pytest.mark.parametrize("scenario,expected", [
    ("external_secret", "external_secret_store"),
    ("oomkill", "oomkill"),
    ("crashloop", "crashloop"),
    ("network_timeout", "upstream_timeout"),
])
def test_evidence_based_rca(scenario, expected):
    engine = TelemetryEngine(log_file=None)
    triggered = engine.inject(scenario)
    incident = engine.get_incident(triggered["incident_id"])
    assert incident["assessment"]["primary"]["key"] == expected
    assert incident["assessment"]["evidence"]
    assert incident["assessment"]["runbook"]
    assert all("scenario" not in str(e).lower() for e in incident["assessment"]["evidence"])


def test_no_event_no_ground_truth_leakage():
    engine = TelemetryEngine(log_file=None)
    m = dict(engine.history[-1]["metrics"])
    m.update(memory_pct=99, error_rate=.2)
    result = investigate(m, [], {"is_anomaly": True, "rules": ["high_memory"]})
    assert result["primary"]["key"] == "unresolved"
    assert result["primary"]["confidence"] < 0.5
