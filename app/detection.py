"""Detektor anomali berbasis angka, bukan chatbot dan bukan diagnosis akar masalah.

Isolation Forest dilatih pada data normal sintetis. Rule threshold dipakai
untuk menjelaskan gejala, tetapi tidak mengganti keputusan model.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

# Urutan fitur harus konsisten antara training dan inferensi (jangan diacak).
FEATURES = ("cpu_pct", "memory_pct", "error_rate", "latency_ms", "ready_pods", "restart_delta", "secret_ready")


@dataclass(frozen=True)
class Detection:
    score: float
    is_anomaly: bool
    rules: list[str]
    features: dict[str, float]


class AnomalyDetector:
    """Fit model sekali di awal dengan 1000 observasi kondisi normal."""
    def __init__(self, seed: int = 2026):
        rng = np.random.default_rng(seed)
        # Tiap kolom: distribusi fitur sehat. Ini dataset buatan, bukan telemetry production.
        healthy = np.column_stack(
            [
                rng.normal(25, 7, 1000).clip(3, 50),
                rng.normal(45, 8, 1000).clip(15, 70),
                rng.normal(0.006, 0.003, 1000).clip(0, 0.02),
                rng.normal(95, 23, 1000).clip(25, 170),
                np.full(1000, 5),
                np.zeros(1000),
                np.ones(1000),
            ]
        )
        # StandardScaler menyetarakan skala; Isolation Forest belajar pola normal.
        self.model = make_pipeline(
            StandardScaler(), IsolationForest(n_estimators=120, contamination=0.025, random_state=seed, n_jobs=1)
        )
        self.model.fit(healthy)

    def score(self, metrics: dict[str, float]) -> Detection:
        """Hitung skor anomali, lalu tambahkan rule indikator yang bisa diaudit.

        is_anomaly berasal dari model. Daftar 'rules' tidak memaksanya jadi True.
        """
        row = np.array([[float(metrics[k]) for k in FEATURES]])
        # Positive score means anomalous; isolation forest decision_function reverses sign.
        score = float(-self.model.decision_function(row)[0])
        rules = []
        if metrics["cpu_pct"] >= 85:
            rules.append("high_cpu")
        if metrics["memory_pct"] >= 90:
            rules.append("high_memory")
        if metrics["error_rate"] >= 0.05:
            rules.append("elevated_error_rate")
        if metrics["latency_ms"] >= 500:
            rules.append("high_latency")
        if metrics["ready_pods"] < 5:
            rules.append("reduced_ready_pods")
        if metrics["restart_delta"] >= 2:
            rules.append("container_restarts")
        if metrics["secret_ready"] == 0:
            rules.append("secret_not_ready")
        return Detection(round(score, 4), score > 0, rules, {key: round(float(metrics[key]), 4) for key in FEATURES})
