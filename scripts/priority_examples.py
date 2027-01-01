"""Generate reproducible *policy examples* for V0.5 (NOT an accuracy benchmark).

Run: python -m scripts.priority_examples --output docs/priority-v05-examples.json
Cases are chosen by the author to illustrate policy branches, not sampled from
real incidents. There are no ground-truth priority labels in this script.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.priority import DEFAULT_CONTEXT, assess_priority, policy

CASES = [
    {
        "name": "quiet_sandbox_unknown_users",
        "metrics": {"error_rate": .002, "ready_pods": 5, "latency_ms": 90},
        "context": {}, "anomaly": False,
    },
    {
        "name": "minor_staging_degradation",
        "metrics": {"error_rate": .02, "ready_pods": 5, "latency_ms": 200},
        "context": {"environment": "staging", "service_tier": "tier3", "affected_users_pct": 5},
        "anomaly": False,
    },
    {
        "name": "regional_production_degradation",
        "metrics": {"error_rate": .12, "ready_pods": 3, "latency_ms": 800},
        "context": {"environment": "production", "service_tier": "tier1",
                    "affected_users_pct": 30, "duration_minutes": 30},
        "anomaly": True,
    },
    {
        "name": "critical_production_outage",
        "metrics": {"error_rate": .72, "ready_pods": 0, "latency_ms": 1800},
        "context": {"environment": "production", "service_tier": "tier0",
                    "affected_users_pct": 85, "duration_minutes": 120},
        "anomaly": True,
    },
    {
        "name": "security_integrity_manual_report",
        "metrics": {"error_rate": .003, "ready_pods": 5, "latency_ms": 90},
        "context": {"environment": "production", "service_tier": "tier1",
                    "affected_users_pct": None, "security_impact": True},
        "anomaly": False,
    },
]


def run_examples() -> dict:
    cases = []
    for case in CASES:
        context = {**DEFAULT_CONTEXT, **case["context"]}
        result = assess_priority(case["metrics"], context, {"is_anomaly": case["anomaly"]})
        cases.append({"name": case["name"], "metrics": case["metrics"], "context": context,
                      "priority": result})
    return {"kind": "illustrative_policy_fixtures_not_accuracy_benchmark",
            "policy_version": policy()["version"], "cases": cases}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    payload = json.dumps(run_examples(), indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
        print(f"Wrote {args.output}")
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
