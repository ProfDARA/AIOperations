"""V0.7 scenario-based *policy conformance* benchmark (NOT incident accuracy).

Reproducible, deterministic safety gates on a fictional signal graph. This test
suite evaluates software invariants, not detection quality, speed, or real MTTR.
Run: python -m scripts.benchmark_v07 --output docs/benchmark-v07.json
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from app.copilot import CopilotConflict, CopilotEngine
from app.correlation import CorrelationEngine

REASON = "Reviewed evidence and proposed changes in the synthetic lab"


def run() -> dict:
    checks = []

    def fabric(path=None):
        f = CorrelationEngine(clock=lambda: datetime(2026, 12, 31, tzinfo=timezone.utc), db_path=path)
        return f, CopilotEngine(f)

    def signal(svc, kind, *, risk=False):
        return {"service": svc, "kind": kind, "correlation_key": "research-sim",
                "metrics": {"error_rate": 0.28, "latency_ms": 800},
                "security_impact": risk,
                "environment": "production" if risk else "sandbox",
                "affected_users_pct": 90 if risk else None}

    def check(name, expected, actual):
        checks.append({"scenario": name, "passed": bool(expected == actual),
                       "expected": expected, "observed": actual})

    # 1: One source is not credible corroboration.
    f, c = fabric()
    g = f.ingest(signal("gateway", "upstream_timeout"))["group"]
    p = c.prepare(g["id"])
    check("single_source_diagnostics_only", "diagnostics_only", p["scope"])
    # 2: no approval before ACK.
    try:
        c.approve(p["id"], reason=REASON)
        outcome = "allowed"
    except CopilotConflict:
        outcome = "rejected"
    check("approval_requires_incident_ack", "rejected", outcome)
    # 3: acknowledging does not stale draft.
    f.acknowledge(g["id"], REASON)
    check("ack_does_not_stale_plan", "draft", c.get(p["id"])["status"])
    # 4: allow approval, but no execution endpoint.
    c.approve(p["id"], reason=REASON)
    sim = c.simulate(p["id"])
    check("simulation_pure_dry_run", "pure_dry_run", sim["simulation"]["mode"])
    # 5: cannot reuse a completed plan.
    try:
        c.simulate(p["id"])
        outcome = "allowed"
    except CopilotConflict:
        outcome = "rejected"
    check("terminal_plan_cannot_rerun", "rejected", outcome)

    # 6: Topology corroboration can propose a review, not a command.
    f2, c2 = fabric()
    f2.ingest(signal("database", "db_connection"))
    g2 = f2.ingest(signal("payments", "upstream_timeout"))["group"]
    p2 = c2.prepare(g2["id"])
    check("corroborated_proposal", "proposed_change", p2["steps"][-1]["kind"])
    # 7: new alert invalidates old plan.
    f2.ingest(signal("gateway", "upstream_timeout"))
    check("new_signal_invalidates_plan", "stale", c2.get(p2["id"])["status"])
    # 8: resolving invalidates new draft.
    p3 = c2.prepare(g2["id"])
    f2.resolve(g2["id"], REASON)
    check("resolution_invalidates_plan", "stale", c2.get(p3["id"])["status"])

    # 9: Safety impact removes all change proposals.
    f3, c3 = fabric()
    f3.ingest(signal("database", "db_connection", risk=True))
    g3 = f3.ingest(signal("payments", "upstream_timeout"))["group"]
    p4 = c3.prepare(g3["id"])
    check("p0_has_no_proposed_change", True, all(s["kind"] == "read_only" for s in p4["steps"]))
    # 10: P0 must explicitly acknowledge the higher risk.
    f3.acknowledge(g3["id"], REASON)
    try:
        c3.approve(p4["id"], reason=REASON)
        outcome = "allowed"
    except CopilotConflict:
        outcome = "rejected"
    check("p0_ack_gate", "rejected", outcome)
    # 11: failure injection must stop downstream simulated steps.
    c3.approve(p4["id"], reason=REASON, risk_acknowledged=True)
    failed = c3.simulate(p4["id"], fail_step="step-2")
    check("failure_injection_stops_simulation", "simulation_failed", failed["status"])

    # 12: plans and audit recover after SQLite restart.
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "v07.sqlite")
        f4, c4 = fabric(path)
        g4 = f4.ingest(signal("gateway", "upstream_timeout"))["group"]
        persisted = c4.prepare(g4["id"])
        f4.db.db.close()
        f5, c5 = fabric(path)
        restored = c5.get(persisted["id"])
        check("sqlite_plan_recovery", "draft", restored["status"])
        f5.db.db.close()

    passed = sum(row["passed"] for row in checks)
    return {
        "name": "V0.7 policy-invariant synthetic scenario battery",
        "dataset": "author-designed deterministic fictional scenarios",
        "scenario_count": len(checks), "passed": passed, "failed": len(checks)-passed,
        "pass_rate": round(passed / len(checks), 4),
        "cases": checks,
        "caveat": "This is policy conformance on designed cases, not real-incident accuracy, external validation, resilience certification, or MTTR evidence."
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="docs/benchmark-v07.json")
    args = parser.parse_args()
    report = run()
    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"V0.7 synthetic policy checks: {report['passed']}/{report['scenario_count']}; wrote {destination}")
    if report["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
