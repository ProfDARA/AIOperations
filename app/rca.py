"""RCA rule-based: alasan kejadian + metrik -> hipotesis -> bukti -> runbook.

Penting: aturan ini bukan bukti kausalitas dan confidence bukan probabilitas.
Label skenario asli dari simulator tidak pernah diberikan ke fungsi ini.
"""
from __future__ import annotations

from typing import Any

# Daftar VERIFIKASI untuk manusia; tidak ada command yang dieksekusi oleh sistem.
RUNBOOKS = {
    "external_secret_store": [
        "Check ClusterSecretStore readiness and its controller events.",
        "Verify secret provider reachability, IAM/token permissions and credential expiry.",
        "Check ExternalSecret status; do not log or print secret values.",
        "Escalate credential rotation or policy changes to authorized owners.",
    ],
    "oomkill": [
        "Inspect pod lastState.terminated.reason and restart history.",
        "Compare container memory usage with limits and recent deployment changes.",
        "Inspect heap or application allocation patterns using approved profiling.",
        "Propose resource changes via reviewed deployment change, not autonomous mutation.",
    ],
    "crashloop": [
        "Review pod events, previous container logs, probes and exit codes.",
        "Check the most recent rollout and startup configuration.",
        "Verify dependency connectivity and configuration without exposing credentials.",
        "Prepare a rollback proposal requiring explicit operator approval.",
    ],
    "upstream_timeout": [
        "Compare upstream request latency, packet loss and service error rates.",
        "Verify endpoints, DNS, load balancer health and service-to-service routing.",
        "Check whether timeouts started after a deployment or policy change.",
        "Do not automatically change firewall or routing configuration.",
    ],
    "unresolved": [
        "Collect additional logs, metrics and events before making a change.",
        "Compare anomaly onset to deployment and configuration history.",
    ],
}


def investigate(metrics: dict[str, float], events: list[dict[str, Any]], detection: dict[str, Any]) -> dict[str, Any]:
    """Buat hipotesis berdasar event/metrics, bukan label jawaban simulator.

    Return 'unresolved' jika metrik mencurigakan tetapi bukti penyebab kurang.
    Confidence hanyalah skor prioritas buatan manusia, TIDAK terkalibrasi.
    """
    reasons = {str(event.get("reason", "")) for event in events}
    messages = " ".join(str(event.get("message", "")) for event in events).lower()
    hypothesis: dict[str, Any] | None = None
    # Urutan if/elif = satu hipotesis utama pertama yang cocok.
    if "UpdateFailed" in reasons and ("clustersecretstore" in messages or metrics["secret_ready"] == 0):
        hypothesis = {
            "key": "external_secret_store", "title": "External secret store not ready", "confidence": 0.94,
            "why": "ExternalSecret UpdateFailed event names an unready ClusterSecretStore.",
        }
    elif "OOMKilled" in reasons and metrics["memory_pct"] > 85:
        hypothesis = {
            "key": "oomkill", "title": "Container memory limit exceeded", "confidence": 0.96,
            "why": "OOMKilled termination aligns with a memory-pressure spike.",
        }
    elif "BackOff" in reasons and metrics["restart_delta"] > 0:
        hypothesis = {
            "key": "crashloop", "title": "Repeated container startup failures", "confidence": 0.92,
            "why": "BackOff events coincide with repeated restarts and reduced pod availability.",
        }
    elif "UpstreamTimeout" in reasons and metrics["latency_ms"] > 500:
        hypothesis = {
            "key": "upstream_timeout", "title": "Upstream dependency timeouts", "confidence": 0.91,
            "why": "Timeout events align with a sharp latency increase and request failures.",
        }
    elif detection["is_anomaly"] or detection["rules"]:
        hypothesis = {
            "key": "unresolved", "title": "Anomaly without confirmed root cause", "confidence": 0.25,
            "why": "Telemetry is unusual, but the event evidence is insufficient for causal attribution.",
        }

    if hypothesis is None:
        return {"status": "healthy", "primary": None, "evidence": [], "runbook": [], "note": "No incident detected."}

    # Evidence selalu ditampilkan: manusia bisa memeriksa dasar kesimpulannya.
    evidence = [{"source": "metric", "field": key, "value": round(float(metrics[key]), 4)}
                for key in ("cpu_pct", "memory_pct", "error_rate", "latency_ms", "ready_pods", "restart_delta", "secret_ready")]
    evidence.extend({"source": "event", "reason": e["reason"], "message": e["message"], "timestamp": e["timestamp"]}
                    for e in events[-5:])
    return {
        "status": "investigating",
        "primary": hypothesis,
        "evidence": evidence,
        "runbook": RUNBOOKS[hypothesis["key"]],
        "note": "Confidence is a hand-designed ranking heuristic, NOT a calibrated probability. No change is executed.",
    }
