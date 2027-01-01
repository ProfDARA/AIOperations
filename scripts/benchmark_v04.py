"""Reproducible V0.4 *development stress suite* (NOT external validation).

Generate a labeled scenario only in this script; investigator gets observed
metrics, events, logs, deployments but NEVER receives the ground-truth label.
Comparison is V0.3's frozen simple rule chain vs V0.4 evidence fusion.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from app.rca import investigate
from app.retrieval import RunbookIndex

LABELS = {
    "external_secret": "external_secret_store", "oomkill": "oomkill",
    "crashloop": "crashloop", "network_timeout": "upstream_timeout",
}
BASELINE_METRICS = {"cpu_pct": 25.0, "memory_pct": 45.0, "error_rate": .006,
                    "latency_ms": 95.0, "ready_pods": 5.0, "restart_delta": 0.0,
                    "secret_ready": 1.0}
SIG = {
    "external_secret": ({"secret_ready": 0.0, "error_rate": .13}, "UpdateFailed",
                        "ClusterSecretStore demo-secret-store is not ready", "Failed to refresh secret: secret store provider unavailable"),
    "oomkill": ({"memory_pct": 98.0, "restart_delta": 2}, "OOMKilled",
                "Container memory limit exceeded", "Out of memory: heap exhausted"),
    "crashloop": ({"restart_delta": 4.0, "ready_pods": 1.0}, "BackOff",
                   "Back-off restarting failed container", "Startup failed: application config missing"),
    "network_timeout": ({"latency_ms": 1600.0, "error_rate": .24}, "UpstreamTimeout",
                        "Gateway timed out connecting upstream", "Upstream timeout: connection timed out"),
}
CONDITIONS = ("clean", "event_missing", "log_missing", "metric_missing",
              "misleading_event", "distractor_deployment", "event_and_log_missing", "mixed_signals")


def legacy_v03(metrics: dict, events: list[dict], detection: dict) -> str:
    """V0.3 decision ordering frozen here for a fair version comparison."""
    reasons = {str(e.get("reason", "")) for e in events}
    messages = " ".join(str(e.get("message", "")) for e in events).lower()
    if "UpdateFailed" in reasons and ("clustersecretstore" in messages or metrics.get("secret_ready") == 0):
        return "external_secret_store"
    if "OOMKilled" in reasons and metrics.get("memory_pct", 0) > 85:
        return "oomkill"
    if "BackOff" in reasons and metrics.get("restart_delta", 0) > 0:
        return "crashloop"
    if "UpstreamTimeout" in reasons and metrics.get("latency_ms", 0) > 500:
        return "upstream_timeout"
    return "unresolved" if (events or detection["is_anomaly"]) else "healthy"


def make_case(label: str, condition: str, rng: random.Random) -> dict:
    """Controlled perturbations simulate missing, conflicting and misleading data."""
    metrics = dict(BASELINE_METRICS)
    metrics["cpu_pct"] += rng.uniform(-8, 8)
    metrics["memory_pct"] += rng.uniform(-9, 9)
    events, logs, deployments = [], [], []
    if label == "unknown":
        # An unlabeled novel failure has abnormal metrics but no positive signature.
        metrics.update(cpu_pct=90.0, memory_pct=76.0, latency_ms=420.0)
    else:
        changes, reason, event_text, log_text = SIG[label]
        metrics.update(changes)
        events.append({"reason": reason, "message": event_text, "timestamp": "2026-12-26T00:00:00Z"})
        logs.append({"level": "ERROR", "message": log_text, "timestamp": "2026-12-26T00:00:02Z"})
    if condition == "event_missing":
        events.clear()
    elif condition == "log_missing":
        logs.clear()
    elif condition == "metric_missing":
        # Explicit missing values; investigator must not crash from absent keys.
        metrics = {}
    elif condition == "misleading_event" and label != "unknown":
        wrong = rng.choice([key for key in SIG if key != label])
        _, reason, event_text, _ = SIG[wrong]
        events = [{"reason": reason, "message": event_text, "timestamp": "2026-12-26T00:00:00Z"}]
    elif condition == "distractor_deployment":
        deployments.append({"version": "demo-2.7", "action": "rolling_update",
                            "timestamp": "2026-12-26T00:00:01Z"})
    elif condition == "event_and_log_missing":
        events.clear()
        logs.clear()
    elif condition == "mixed_signals" and label != "unknown":
        wrong = rng.choice([key for key in SIG if key != label])
        _, reason, event_text, log_text = SIG[wrong]
        events.insert(0, {"reason": reason, "message": event_text, "timestamp": "2026-12-26T00:00:00Z"})
        logs.insert(0, {"level": "WARN", "message": log_text, "timestamp": "2026-12-26T00:00:01Z"})
    return {"metrics": metrics, "events": events, "logs": logs,
            "deployments": deployments, "detection": {"is_anomaly": True, "rules": []}}


def run_stress(seed: int = 4242, repeats: int = 12) -> dict:
    if not 1 <= repeats <= 500:
        raise ValueError("repeats must be 1..500")
    rng = random.Random(seed)
    retriever = RunbookIndex()
    # Each (condition, class) gets exactly repeats samples; this avoids case mix bias.
    by_condition = defaultdict(lambda: {"n_known": 0, "legacy_top1": 0, "v04_top1": 0,
                                        "v04_top3": 0, "v04_abstain": 0, "evidence_valid": 0})
    known_total = 0
    unknown_n = 0
    unknown_abstentions = 0
    v04_rr = []
    all_predictions = []
    for condition in CONDITIONS:
        for label in (*LABELS, "unknown"):
            for _ in range(repeats):
                case = make_case(label, condition, rng)
                v04 = investigate(**case, retriever=retriever)
                old = legacy_v03(case["metrics"], case["events"], case["detection"])
                pred = v04["primary"]["key"] if v04["primary"] else "healthy"
                expected = LABELS.get(label, "unresolved")
                evidence_ids = {entry["id"] for entry in v04["evidence"]}
                referenced = set(v04["primary"].get("evidence_ids", [])) if v04["primary"] else set()
                valid = referenced.issubset(evidence_ids)
                all_predictions.append(pred)
                if label == "unknown":
                    unknown_n += 1
                    unknown_abstentions += int(pred == "unresolved")
                    continue
                row = by_condition[condition]
                row["n_known"] += 1
                row["legacy_top1"] += int(old == expected)
                row["v04_top1"] += int(pred == expected)
                ranked = [candidate["key"] for candidate in v04["hypotheses"][:3]]
                row["v04_top3"] += int(expected in ranked)
                row["v04_abstain"] += int(pred == "unresolved")
                row["evidence_valid"] += int(valid)
                known_total += 1
                v04_rr.append(1.0 / (1 + ranked.index(expected)) if expected in ranked else 0.0)
    summary = {}
    for name, row in by_condition.items():
        n = row["n_known"]
        summary[name] = {"known_cases": n, "legacy_top1": round(row["legacy_top1"] / n, 4),
                         "v04_top1": round(row["v04_top1"] / n, 4),
                         "v04_top3": round(row["v04_top3"] / n, 4),
                         "v04_abstention_rate": round(row["v04_abstain"] / n, 4),
                         "evidence_id_integrity": round(row["evidence_valid"] / n, 4)}
    # All conditions are balanced, so unweighted mean = global mean over cases.
    return {
        "version": "0.4.0", "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "seed": seed, "repeats_per_class_condition": repeats,
        "conditions": list(CONDITIONS), "known_cases": known_total, "unknown_cases": unknown_n,
        "legacy_top1_overall": round(statistics.mean(v["legacy_top1"] for v in summary.values()), 4),
        "v04_top1_overall": round(statistics.mean(v["v04_top1"] for v in summary.values()), 4),
        "v04_top3_overall": round(statistics.mean(v["v04_top3"] for v in summary.values()), 4),
        "v04_mrr": round(statistics.mean(v04_rr), 4),
        "unknown_abstention_rate": round(unknown_abstentions / unknown_n, 4),
        "per_condition": summary,
        "limitations": [
            "This is a hand-authored synthetic development stress suite, NOT independent evaluation.",
            "Runbook content and RCA heuristics share the same predefined failure families.",
            "Top-3 may include candidates that fail the >=2-source confirmation gate.",
            "Unknown class is stylized (abnormal metrics without corroborating event/log).",
            "Ranking scores are not probabilities; no production incident or causal ground truth is validated.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=4242)
    parser.add_argument("--repeats", type=int, default=12)
    parser.add_argument("--output", type=Path, default=Path("docs/benchmark-v04.json"))
    args = parser.parse_args()
    result = run_stress(args.seed, args.repeats)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
