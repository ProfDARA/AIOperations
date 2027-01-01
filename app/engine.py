"""Engine simulasi: metrik + events + logs + deployment PALSU.

Urutan utama: inject() -> tick() -> _sample() -> detector.score() ->
rca.investigate(). Lihat docs/CODE_WALKTHROUGH.md untuk penjelasan pemula.
"""
from __future__ import annotations

import json
import threading
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np
from prometheus_client import CollectorRegistry, Gauge, generate_latest

from .detection import AnomalyDetector
from .rca import investigate
from .retrieval import RunbookIndex

# Daftar putih skenario. Input API tidak bisa menjalankan command arbitrary.
SCENARIOS = ("healthy", "external_secret", "oomkill", "crashloop", "network_timeout")
# Baseline metrik sehat dan nama fitur yang diekspor sebagai Prometheus gauges.
BASE = {"cpu_pct": 25.0, "memory_pct": 45.0, "error_rate": 0.006, "latency_ms": 95.0,
        "ready_pods": 5.0, "restart_delta": 0.0, "secret_ready": 1.0}

# Template event fiktif. Reason string sengaja eksplisit untuk demo, bukan real RCA benchmark.
# Sample application log templates are independent of Kubernetes event reasons.
# No sensitive or production data is collected in this sandbox.
APP_LOGS = {
    "external_secret": ("ERROR", "Failed to refresh secret: secret store provider unavailable"),
    "oomkill": ("ERROR", "Out of memory: heap exhausted during request processing"),
    "crashloop": ("ERROR", "Startup failed: required application config was not loaded"),
    "network_timeout": ("ERROR", "Upstream timeout: connection timed out while calling backend"),
}

EVENTS = {
    "external_secret": ("Warning", "UpdateFailed", 'error processing spec.dataFrom[0].extract: ClusterSecretStore "demo-secret-store" is not ready'),
    "oomkill": ("Warning", "OOMKilled", "Container terminated: memory limit exceeded"),
    "crashloop": ("Warning", "BackOff", "Back-off restarting failed container demo-app"),
    "network_timeout": ("Warning", "UpstreamTimeout", "Gateway timed out while connecting to demo-upstream"),
}


class TelemetryEngine:
    """Stateful simulator (single process), aman diakses dari tick timer dan HTTP.

    History disimpan di RAM; contoh ini TIDAK menyambung ke Kubernetes nyata.
    """
    def __init__(self, seed: int = 2026, log_file: str | None = None, window_ticks: int = 9):
        # RLock diperlukan karena inject() memanggil tick() saat lock sudah dipegang.
        self.lock = threading.RLock()
        self.rng = np.random.default_rng(seed + 193)  # Independent RNG stream from detector training.
        self.detector = AnomalyDetector(seed=seed)
        # Batas deque mencegah histori demo tumbuh tanpa batas.
        self.history: deque[dict] = deque(maxlen=180)
        self.events: deque[dict] = deque(maxlen=250)
        self.logs: deque[dict] = deque(maxlen=250)
        self.deployments: deque[dict] = deque(maxlen=80)
        self.retriever = RunbookIndex()
        self.incidents: deque[dict] = deque(maxlen=50)
        self.scenario = "healthy"
        self.window_ticks = window_ticks
        self.ticks_left = 0
        self.active_id: str | None = None
        self.tick_count = 0
        self.log_file = Path(log_file) if log_file else None
        self.registry = CollectorRegistry()
        self.gauges = {name: Gauge(f"aiops_demo_{name}", f"Synthetic {name} telemetry", registry=self.registry)
                       for name in BASE}
        self.anomaly_gauge = Gauge("aiops_demo_anomaly", "Isolation Forest anomaly (1=flagged)", registry=self.registry)
        self.incident_gauge = Gauge("aiops_demo_active_incident", "Synthetic incident active", registry=self.registry)
        self.tick()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def _sample(self) -> dict[str, float]:
        """Satu observasi sintetis; skenario aktif mengubah sebagian angka.

        Angka ini bukan hasil pengukuran hardware atau Kubernetes sungguhan.
        """
        m = {
            "cpu_pct": float(np.clip(self.rng.normal(25, 6), 1, 100)),
            "memory_pct": float(np.clip(self.rng.normal(45, 7), 1, 100)),
            "error_rate": float(np.clip(self.rng.normal(.006, .003), 0, 1)),
            "latency_ms": float(np.clip(self.rng.normal(95, 18), 1, 3000)),
            "ready_pods": 5.0, "restart_delta": 0.0, "secret_ready": 1.0,
        }
        if self.scenario == "external_secret":
            m.update(error_rate=.16, latency_ms=410, ready_pods=2.0, secret_ready=0.0)
        elif self.scenario == "oomkill":
            m.update(cpu_pct=89, memory_pct=98, error_rate=.12, latency_ms=780, ready_pods=3.0, restart_delta=2.0)
        elif self.scenario == "crashloop":
            m.update(error_rate=.21, latency_ms=520, ready_pods=1.0, restart_delta=4.0)
        elif self.scenario == "network_timeout":
            m.update(error_rate=.28, latency_ms=1600)
        return {key: round(value, 4) for key, value in m.items()}

    def _log(self, level: str, reason: str, message: str, incident_id: str | None = None) -> dict:
        """Simpan event di RAM dan, bila aktif, append satu baris JSONL untuk Alloy."""
        entry = {"timestamp": self._now(), "level": level, "reason": reason, "message": message,
                 "service": "demo-app", "namespace": "sandbox", "incident_id": incident_id,
                 "source": "k8s_event"}
        self.events.append(entry)
        if self.log_file:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)
            with self.log_file.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def _app_log(self, level: str, message: str, incident_id: str | None = None) -> dict:
        """Write an application log that Alloy can collect, separate from K8s events."""
        entry = {"timestamp": self._now(), "level": level, "message": message,
                 "service": "demo-app", "namespace": "sandbox", "source": "app_log",
                 "incident_id": incident_id}
        self.logs.append(entry)
        if self.log_file:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)
            with self.log_file.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def _deployment(self, incident_id: str, action: str, version: str) -> dict:
        """Record a synthetic rollout marker. Temporal co-occurrence != causation."""
        change = {"timestamp": self._now(), "action": action, "version": version,
                  "service": "demo-app", "incident_id": incident_id}
        self.deployments.append(change)
        return change

    def tick(self) -> dict:
        """Satu putaran: sample -> detect -> export -> correlate -> update incident.

        Dipanggil oleh timer 5 detik ATAU segera setelah user injeksi skenario.
        """
        with self.lock:
            if self.scenario != "healthy" and self.ticks_left <= 0:
                self.scenario = "healthy"
                self.active_id = None
            m = self._sample()
            # Detektor tidak menerima label skenario; hanya angka metrik.
            result = self.detector.score(m)
            detection = {"score": result.score, "is_anomaly": result.is_anomaly, "rules": result.rules}
            self.tick_count += 1
            sample = {"timestamp": self._now(), "metrics": m, "detection": detection}
            self.history.append(sample)
            for key, gauge in self.gauges.items():
                gauge.set(m[key])
            self.anomaly_gauge.set(int(result.is_anomaly))
            self.incident_gauge.set(int(self.scenario != "healthy"))

            if self.active_id:
                if self.tick_count % 3 == 0 or self.ticks_left == self.window_ticks:
                    level, reason, message = EVENTS[self.scenario]
                    self._log(level, reason, message, self.active_id)
                # Korelasi sederhana: hubungkan event melalui incident_id yang sama.
                related_events = [e for e in self.events if e["incident_id"] == self.active_id]
                related_logs = [entry for entry in self.logs if entry["incident_id"] == self.active_id]
                related_deployments = [entry for entry in self.deployments if entry["incident_id"] == self.active_id]
                assessment = investigate(m, related_events, detection, logs=related_logs,
                                         deployments=related_deployments, retriever=self.retriever)
                current = next((item for item in self.incidents if item["id"] == self.active_id), None)
                if current is not None:
                    # Every timeline entry has a source tag. Displayed in the new GUI.
                    timeline = sorted([*related_events, *related_logs, *related_deployments],
                                      key=lambda entry: entry["timestamp"])
                    current.update(latest=sample, assessment=assessment, events=related_events[-20:],
                                   logs=related_logs[-20:], deployments=related_deployments[-10:],
                                   timeline=timeline[-40:])
                self.ticks_left -= 1
            elif self.tick_count % 6 == 0:
                self._log("INFO", "Heartbeat", "Synthetic workload healthy")
                self._app_log("INFO", "Health probe successful")
            return sample

    def inject(self, scenario: str) -> dict:
        """Aktifkan kegagalan SINTETIS; respons langsung punya snapshot terbaru."""
        if scenario not in SCENARIOS:
            raise ValueError("Unknown scenario")
        with self.lock:
            self.scenario = scenario
            self.active_id = str(uuid4()) if scenario != "healthy" else None
            self.ticks_left = self.window_ticks if self.active_id else 0
            if self.active_id:
                self.incidents.appendleft({"id": self.active_id, "started_at": self._now(),
                                           "latest": {}, "assessment": {}, "events": [],
                                           "logs": [], "deployments": [], "timeline": []})
                # Generate distinct observability sources. Crashloop has a recent
                # rollout; external_secret gets a distractor unrelated rollout.
                level, message = APP_LOGS[scenario]
                self._app_log(level, message, self.active_id)
                if scenario in ("crashloop", "external_secret"):
                    self._deployment(self.active_id, "rolling_update", "demo-app-1.4.2")
            snapshot = self.tick()
            return {"scenario": self.scenario, "incident_id": self.active_id, "latest": snapshot}

    def overview(self) -> dict:
        """Snapshot ringkas yang dibaca frontend setiap 5 detik."""
        with self.lock:
            latest = self.history[-1]
            return {"mode": "SANDBOX", "scenario": self.scenario, "ticks_left": self.ticks_left,
                    "latest": latest, "history": list(self.history)[-60:],
                    "incident_count": len(self.incidents), "recent_events": list(self.events)[-8:]}

    def list_incidents(self) -> list[dict]:
        """Daftar ringkas untuk panel Incident ledger."""
        with self.lock:
            return [{"id": item["id"], "started_at": item["started_at"],
                     "primary": item["assessment"].get("primary"),
                     "anomaly": item["latest"].get("detection", {}).get("is_anomaly", False)}
                    for item in self.incidents]

    def get_incident(self, incident_id: str) -> dict | None:
        with self.lock:
            item = next((x for x in self.incidents if x["id"] == incident_id), None)
            if item is None:
                return None
            # Explicit copy so FastAPI never serializes while the simulator mutates this object.
            return json.loads(json.dumps(item))

    def metrics(self) -> bytes:
        """Prometheus scraping entry point: ekspor gauge dari registry lokal."""
        with self.lock:
            return generate_latest(self.registry)
