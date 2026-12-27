"""Uji kewarasan sistem memakai contoh sehat + 4 failure SINTETIS.

Hasilnya bukan validasi pada data nyata: reason event sudah menjelaskan kelasnya.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score

from app.engine import SCENARIOS, TelemetryEngine

# Ground-truth benchmark disimpan TERPISAH dari input engine dan RCA.
EXPECTED_RCA = {
    "external_secret": "external_secret_store",
    "oomkill": "oomkill",
    "crashloop": "crashloop",
    "network_timeout": "upstream_timeout",
}


def run_benchmark(repeats: int = 25) -> dict:
    """Ulangi lima skenario, ukur confusion matrix dan RCA easy Top-1."""
    engine = TelemetryEngine(log_file=None)
    truths, preds, rca_correct, detection_times = [], [], [], []
    # Ada 1 kelas sehat + 4 kelas gagal; setiap injeksi menghasilkan sampel baru.
    for scenario in SCENARIOS:
        for _ in range(repeats):
            started = time.perf_counter()
            result = engine.inject(scenario)
            detection_times.append((time.perf_counter() - started) * 1000)
            predicted = result["latest"]["detection"]["is_anomaly"]
            # Label jawaban hanya untuk perhitungan akurasi SETELAH inferensi.
            truths.append(int(scenario != "healthy"))
            preds.append(int(predicted))
            if scenario != "healthy":
                assessment = engine.get_incident(result["incident_id"])["assessment"]
                rca_correct.append(int(assessment["primary"]["key"] == EXPECTED_RCA[scenario]))
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset": "fresh RNG synthetic sandbox observations only; 5 scenarios; independent of model healthy training RNG state",
        "per_scenario": repeats,
        "examples": len(truths),
        "confusion_matrix_rows_true_0_1_cols_pred_0_1": confusion_matrix(truths, preds, labels=[0, 1]).tolist(),
        "anomaly_precision": round(float(precision_score(truths, preds, zero_division=0)), 4),
        "anomaly_recall": round(float(recall_score(truths, preds, zero_division=0)), 4),
        "anomaly_f1": round(float(f1_score(truths, preds, zero_division=0)), 4),
        "rca_top1_easy_synthetic": round(sum(rca_correct) / len(rca_correct), 4),
        "median_injection_and_inference_ms": round(float(sorted(detection_times)[len(detection_times) // 2]), 3),
        "limitations": [
            "Correlated synthetic scenarios are simplistic; event reason explicitly indicates failure category.",
            "No real-world logs, metrics, Kubernetes state or external validation used.",
            "RCA Top-1 is an easy closed-set rule-based sanity check, NOT scientific SOTA evidence.",
            "Confidence scores are hand-authored, not statistically calibrated.",
            "False-positive rate under unseen failure modes is unknown.",
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=25)
    parser.add_argument("--output", type=Path, default=Path("docs/benchmark-results.json"))
    args = parser.parse_args()
    if not 1 <= args.repeats <= 500:
        parser.error("--repeats must be within 1..500")
    result = run_benchmark(args.repeats)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
