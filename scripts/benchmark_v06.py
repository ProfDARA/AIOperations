"""V0.6 synthetic alert grouping and dedup benchmark (NOT production accuracy).

Ground truth is the fictional *episode id*; it is never passed to the engine.
This tests failure modes of simplistic correlation based on trace labels alone.
Metrics compare pairwise event grouping; duplicates are included as firings.

Run: python -m scripts.benchmark_v06 --seed 606 --repeats 12 \\
         --output docs/benchmark-v06.json
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from random import Random

from app.correlation import CorrelationEngine, POLICY


def pairwise(true: list[str], pred: list[str]) -> dict:
    """Pairwise P/R/F1, no scikit-learn or accidental causal language."""
    tp = fp = fn = 0
    for i, a in enumerate(true):
        for j in range(i+1, len(true)):
            same = a == true[j]
            grouped = pred[i] == pred[j]
            tp += bool(same and grouped)
            fp += bool(not same and grouped)
            fn += bool(same and not grouped)
    # Undefined denominators are null, not deceptively reported as zero.
    precision = tp/(tp+fp) if tp+fp else None
    recall = tp/(tp+fn) if tp+fn else None
    f1 = (2*precision*recall/(precision+recall) if precision is not None and
          recall is not None and precision+recall else
          0.0 if precision is not None and recall is not None else None)
    return {"precision": round(precision, 4) if precision is not None else None,
            "recall": round(recall, 4) if recall is not None else None,
            "f1": round(f1, 4) if f1 is not None else None, "tp": tp, "fp": fp, "fn": fn}


def run(seed: int = 606, repeats: int = 12) -> dict:
    if repeats < 1 or repeats > 100:
        raise ValueError("Repeats must be between 1 and 100")
    rng = Random(seed)
    time = [datetime(2026, 1, 1, tzinfo=timezone.utc)]
    fabric = CorrelationEngine(clock=lambda: time[0])
    truth, predicted, baseline, conditions = [], [], [], []
    id_counter = [0]

    def emit(condition: str, episode: str, trace: str | None,
             service: str, kind: str, advance: int = 1) -> None:
        time[0] += timedelta(seconds=advance)
        id_counter[0] += 1
        # Independent variation in numeric symptoms, engine receives no true label.
        err = rng.choice([.03, .12, .31, .69])
        result = fabric.ingest({"service": service, "kind": kind,
                                "correlation_key": trace,
                                "event_id": f"event-{id_counter[0]}",
                                "metrics": {"error_rate": err, "latency_ms": 1000}})
        truth.append(episode)
        predicted.append(result["group"]["id"])
        baseline.append(trace or f"{service}:{kind}")
        conditions.append(condition)

    for repeat in range(repeats):
        # Distinct clock windows keep independent episodes separate; baseline is
        # intentionally blind to time when correlation key collides.
        time[0] += timedelta(seconds=300)
        trace = f"cascade-{repeat}"
        episode = f"cascade-{repeat}"
        for svc, kind in [("database", "db_connection"), ("payments", "upstream_timeout"),
                          ("gateway", "upstream_timeout"), ("frontend", "error_spike")]:
            emit("dependency_cascade", episode, trace, svc, kind)
        for _ in range(7):
            emit("alert_storm", episode, trace, "gateway", "upstream_timeout")

        time[0] += timedelta(seconds=300)
        collision = f"collision-{repeat}"
        emit("trace_collision", f"payment-independent-{repeat}", collision, "payments", "pod_unready")
        emit("trace_collision", f"catalog-independent-{repeat}", collision, "catalog", "cpu_high")

        time[0] += timedelta(seconds=300)
        missing = f"no-trace-{repeat}"
        emit("trace_missing", missing, None, "payments", "upstream_timeout")
        emit("trace_missing", missing, None, "gateway", "upstream_timeout")

        time[0] += timedelta(seconds=300)
        reused_trace = f"reused-{repeat}"
        emit("time_expiry", f"old-{repeat}", reused_trace, "payments", "error_spike")
        time[0] += timedelta(seconds=POLICY_WINDOW + 15)
        emit("time_expiry", f"new-{repeat}", reused_trace, "payments", "error_spike")

    aggregate = {"naive_trace_only": pairwise(truth, baseline),
                 "v06_dependency_window": pairwise(truth, predicted)}
    per_condition = {}
    for condition in sorted(set(conditions)):
        idx = [i for i, c in enumerate(conditions) if c == condition]
        per_condition[condition] = {
            "n": len(idx),
            "naive_trace_only": pairwise([truth[i] for i in idx], [baseline[i] for i in idx]),
            "v06_dependency_window": pairwise([truth[i] for i in idx], [predicted[i] for i in idx]),
        }
    return {"version": "0.6.0", "kind": "synthetic_development_benchmark",
            "seed": seed, "repeats": repeats, "firings": len(truth),
            "caveats": [
                "Author-generated toy topology, source types and true episodes; not an independent test set.",
                "Pairwise F1 measures episode grouping, not RCA accuracy or alert detection accuracy.",
                "Trace missing remains a known recall failure, even in V0.6.",
                "Per-condition precision/recall may be null when the denominator is zero.",
                "No measured production reliability, precision, or alert noise reduction is implied.",
            ],
            "baseline": "Naive: group by trace ID (or service+kind if absent), no time/dependency gate.",
            "v06": "Group by time window plus ancestry relation; dedup service+kind firings.",
            "aggregate": aggregate,
            "per_condition": per_condition,
            "dedup_firings": fabric.stats()["deduplicated_firings"],
            "created_groups": fabric.counts["group_created"],
            "topology_root_status": "hypothesis_only",
        }


POLICY_WINDOW = POLICY["correlation_window_seconds"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=606)
    parser.add_argument("--repeats", type=int, default=12)
    parser.add_argument("--output", default="docs/benchmark-v06.json")
    args = parser.parse_args()
    result = run(seed=args.seed, repeats=args.repeats)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result["aggregate"], indent=2))
    print(f'firings={result["firings"]}, dedup={result["dedup_firings"]}, groups={result["created_groups"]}')


if __name__ == "__main__":
    main()
