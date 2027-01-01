"""Reproducible *fictional* alert bundles. No data is read from the host.

Each generated correlation key is unique per click, keeping separate demo runs
independent. All event identifiers are generated locally; user-supplied commands,
URLs and cloud resources are never involved.
"""
from __future__ import annotations

from uuid import uuid4

from .correlation import CorrelationEngine

DEMO_SCENARIOS = ("database_cascade", "noisy_retries", "independent_failures", "high_impact")


def inject_scenario(fabric: CorrelationEngine, scenario: str) -> dict:
    if scenario not in DEMO_SCENARIOS:
        raise ValueError("Unknown synthetic V0.6 scenario")
    trace = "sim-" + uuid4().hex[:16]

    def signal(service: str, kind: str, metrics: dict, **extra: object) -> dict:
        return {"source": "synthetic", "service": service, "kind": kind,
                "metrics": metrics, "correlation_key": trace, "event_id": "evt-" + uuid4().hex,
                **extra}

    if scenario == "database_cascade":
        batch = [
            signal("database", "db_connection", {"error_rate": .48, "latency_ms": 3500, "ready_pods": 1}),
            signal("payments", "upstream_timeout", {"error_rate": .32, "latency_ms": 2200}),
            signal("gateway", "upstream_timeout", {"error_rate": .3, "latency_ms": 1900}),
            signal("frontend", "error_spike", {"error_rate": .25, "latency_ms": 800}),
        ]
        # Eight repeats are real distinct alert firings, not repeated HTTP retries.
        batch.extend(signal("gateway", "upstream_timeout", {"error_rate": .3, "latency_ms": 1900}) for _ in range(8))
    elif scenario == "noisy_retries":
        batch = [signal("gateway", "error_spike", {"error_rate": .17, "latency_ms": 700}) for _ in range(20)]
    elif scenario == "independent_failures":
        # Deliberately reused trace ID but services are sibling consumers, not
        # ancestors/descendants; dependency gate must create separate groups.
        batch = [signal("payments", "pod_unready", {"ready_pods": 0, "error_rate": .2}),
                 signal("catalog", "cpu_high", {"error_rate": .06, "latency_ms": 250})]
    else:
        batch = [signal("payments", "error_spike", {"error_rate": .75, "latency_ms": 3000, "ready_pods": 0},
                        environment="production", security_impact=True, affected_users_pct=85)]
    responses = [fabric.ingest(alert) for alert in batch]
    ids = list(dict.fromkeys(item["group"]["id"] for item in responses if item["group"]))
    return {"scenario": scenario, "trace": trace, "fire_count": len(batch), "group_ids": ids,
            "group_count": len(ids), "dedup_count": sum(item["deduplicated"] for item in responses),
            "note": "Synthetic-only, no infrastructure touched."}
