"""V0.5: deterministic, explainable incident priority calculation.

This is *triage policy*, not root-cause detection or a trained classifier.
The function has no access to the simulator's scenario label and never calls an
LLM, an alerting endpoint, or a remediation tool. Change thresholds with tests.

Inputs:
  metrics: technical symptoms (error rate, pod readiness, latency)
  context: human-declared business impact (tier, affected users, environment)
  detection: ML anomaly flag (only a small supporting signal)
  assessment: RCA result, used only for a diagnostic uncertainty *warning*

Return ``auto_level`` even when manually overridden elsewhere so audits can
compare the operator's choice with the calculated recommendation.
"""
from __future__ import annotations

from typing import Any, Mapping

POLICY_VERSION = "0.5.0"
LEVELS = ("P0", "P1", "P2", "P3", "P4")
# Demonstration response targets; NOT a contractual on-call SLA.
RESPONSE_TARGET_MINUTES = {"P0": 5, "P1": 15, "P2": 60, "P3": 240, "P4": 1440}
THRESHOLDS = ((80, "P0"), (60, "P1"), (40, "P2"), (20, "P3"), (0, "P4"))
DEFAULT_CONTEXT: dict[str, Any] = {
    "environment": "sandbox",             # 'production' is only a WHAT-IF label
    "service_tier": "tier2",               # tier0 most critical, tier3 least
    "affected_users_pct": None,            # missing != zero affected users
    "duration_minutes": 0,                # operator-declared duration
    "security_impact": False,
    "data_integrity_risk": False,
}
ENVIRONMENTS = ("sandbox", "development", "staging", "production")
TIERS = ("tier0", "tier1", "tier2", "tier3")
TIER_POINTS = {"tier0": 18, "tier1": 13, "tier2": 7, "tier3": 2}
ENV_POINTS = {"sandbox": 0, "development": 0, "staging": 3, "production": 8}


def policy() -> dict[str, Any]:
    """Expose policy without accepting mutable thresholds through the API."""
    return {
        "version": POLICY_VERSION,
        "thresholds": [{"minimum_score": threshold, "level": level} for threshold, level in THRESHOLDS],
        "response_target_minutes": dict(RESPONSE_TARGET_MINUTES),
        "weights": {
            "error_rate_max": 18, "pods_unavailable_max": 14,
            "latency_max": 8, "users_affected_max": 24,
            "service_tier_max": 18, "environment_max": 8,
            "duration_max": 8, "anomaly_support": 2,
        },
        "hard_gates": [
            "production + security impact or data integrity risk => P0",
            "production + tier0 + >=50% users affected + >=20% errors => P0",
            "non-production security/data risk => at least P1",
        ],
        "constraints": [
            "Missing affected_users_pct is unknown, not 0%.",
            "RCA uncertainty never lowers incident priority.",
            "Human override is audited and never executes notifications or remediation.",
            "Response targets are lab examples, not SLAs.",
        ],
    }


def assess_priority(metrics: Mapping[str, Any], context: Mapping[str, Any],
                    detection: Mapping[str, Any] | None = None,
                    assessment: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Calculate priority from impact signals, independent of an RCA hypothesis.

    The point scale is deliberately *not* calibrated. Thresholds and business
    factors must be validated against real postmortems before any production use.
    """
    signals: list[dict[str, Any]] = []
    missing_inputs: list[str] = []

    def add(code: str, points: float, reason: str, source: str) -> None:
        if points:
            signals.append({"code": code, "points": round(points, 2),
                            "reason": reason, "source": source})

    def number(key: str) -> float | None:
        value = metrics.get(key)
        if value is None or isinstance(value, bool):
            missing_inputs.append(f"metrics.{key}")
            return None
        try:
            value = float(value)
        except (ValueError, TypeError, OverflowError):
            missing_inputs.append(f"metrics.{key}")
            return None
        if not (-float("inf") < value < float("inf")):
            missing_inputs.append(f"metrics.{key}")
            return None
        return value

    error = number("error_rate")
    if error is not None:
        # Note: baseline rate is fractional (e.g. .2 = 20%), never 20.
        er = max(0.0, min(error, 1.0))
        pts = (18 if er >= .5 else 15 if er >= .2 else 12 if er >= .1 else
               8 if er >= .05 else 3 if er >= .01 else 0)
        add("error_rate", pts, f"Observed error rate {er*100:.1f}%", "metric:error_rate")

    pods = number("ready_pods")
    if pods is not None:
        # Demo workload is configured with five desired pods (not auto-discovered).
        unavailable = max(0.0, min(5.0, 5.0 - pods))
        add("pod_availability", 14 * unavailable / 5,
            f"{unavailable:g} of 5 expected demo pods unavailable", "metric:ready_pods")

    latency = number("latency_ms")
    if latency is not None:
        pts = 8 if latency >= 1500 else 6 if latency >= 750 else 4 if latency >= 350 else 2 if latency >= 180 else 0
        add("latency", pts, f"Synthetic latency {latency:g} ms", "metric:latency_ms")

    affected = context.get("affected_users_pct")
    if affected is None:
        missing_inputs.append("context.affected_users_pct")
        affected_pct = None
    else:
        # API validation bounds this field; clamp inside pure function defensively.
        affected_pct = max(0.0, min(100.0, float(affected)))
        add("affected_users", affected_pct / 100 * 24,
            f"Operator estimated {affected_pct:g}% affected users", "context:affected_users_pct")

    tier = context.get("service_tier", DEFAULT_CONTEXT["service_tier"])
    add("service_tier", TIER_POINTS[tier], f"Operator-declared {tier} criticality", "context:service_tier")
    environment = context.get("environment", "sandbox")
    add("environment", ENV_POINTS[environment], f"Simulated {environment} environment", "context:environment")
    duration = int(context.get("duration_minutes", 0))
    duration_points = 8 if duration >= 240 else 6 if duration >= 60 else 3 if duration >= 15 else 0
    add("duration", duration_points, f"Operator-declared duration {duration} minutes", "context:duration_minutes")

    if detection and detection.get("is_anomaly"):
        add("anomaly", 2, "ML flagged unusual telemetry (support only)", "detector:anomaly")

    raw_score = round(min(100.0, sum(s["points"] for s in signals)), 2)
    level = next(level for threshold, level in THRESHOLDS if raw_score >= threshold)
    hard_gate: str | None = None
    security = bool(context.get("security_impact"))
    integrity = bool(context.get("data_integrity_risk"))
    if environment == "production" and (security or integrity):
        level = "P0"
        hard_gate = "Production security impact or data integrity risk reported by operator."
    elif environment == "production" and tier == "tier0" and affected_pct is not None and affected_pct >= 50 and error is not None and error >= .2:
        level = "P0"
        hard_gate = "Critical production service, high customer impact and elevated errors."
    elif security or integrity:
        # Priority numeric order: P0 is highest, P4 is lowest.
        if LEVELS.index(level) > LEVELS.index("P1"):
            level = "P1"
        hard_gate = "Non-production security or integrity impact warrants manual escalation."
    if hard_gate:
        signals.append({"code": "hard_gate", "points": 0, "reason": hard_gate,
                        "source": "context:security_impact" if security else "context:data_integrity_risk"})

    unresolved = assessment is not None and (assessment.get("primary") or {}).get("key") == "unresolved"
    return {
        "policy_version": POLICY_VERSION,
        "auto_level": level,
        "level": level,  # engine may replace this with a human override
        "score": raw_score,
        "response_target_minutes": RESPONSE_TARGET_MINUTES[level],
        "signals": signals,
        "hard_gate": hard_gate,
        "missing_inputs": missing_inputs,
        "needs_review": bool(missing_inputs or unresolved),
        "diagnosis_unresolved": bool(unresolved),
        "override": None,
        "note": "Heuristic triage, NOT an SLA or calibrated risk probability. No paging or remediation.",
    }
