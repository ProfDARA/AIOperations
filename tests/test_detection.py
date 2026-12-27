from app.detection import AnomalyDetector
from app.engine import BASE, TelemetryEngine


def test_detector_flags_obvious_failure():
    detector = AnomalyDetector()
    failing = dict(BASE, cpu_pct=98, memory_pct=99, error_rate=.25, latency_ms=1400,
                   ready_pods=1, restart_delta=5, secret_ready=0)
    result = detector.score(failing)
    assert result.is_anomaly
    assert {"high_cpu", "high_memory", "secret_not_ready", "container_restarts"} <= set(result.rules)


def test_generated_scenarios_trigger_anomaly():
    engine = TelemetryEngine(log_file=None)
    for scenario in ("external_secret", "oomkill", "crashloop", "network_timeout"):
        result = engine.inject(scenario)
        assert result["latest"]["detection"]["is_anomaly"], scenario
