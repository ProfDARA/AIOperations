"""V0.4 explainable, multi-source root-cause ranking.

Inputs are metrics, Kubernetes-like events, application logs and deployment records.
Each signal produces an evidence ID, making the decision inspectable in the GUI.
The score is **heuristic**, never a calibrated probability or causal proof.
"""
from __future__ import annotations

from typing import Any

from .retrieval import RunbookIndex

# Candidates are *not* selected by any simulator ground-truth label.
TITLES = {
    "external_secret_store": "External secret store not ready",
    "oomkill": "Container memory limit exceeded",
    "crashloop": "Repeated container startup failures",
    "upstream_timeout": "Upstream dependency timeouts",
    "unresolved": "Anomaly without confirmed root cause",
}


def _matches(text: str, words: tuple[str, ...]) -> bool:
    return any(w in text.lower() for w in words)


def investigate(
    metrics: dict[str, float],
    events: list[dict[str, Any]],
    detection: dict[str, Any],
    *,
    logs: list[dict[str, Any]] | None = None,
    deployments: list[dict[str, Any]] | None = None,
    retriever: RunbookIndex | None = None,
) -> dict[str, Any]:
    """Rank hypotheses by independent sources and attach exact evidence IDs.

    Rules deliberately require >=2 *different* sources to assign a known cause.
    A single loud event or high memory reading is insufficient to 'confirm' RCA.
    A noisy deployment is shown for context but not taken as causal evidence.
    """
    logs = logs or []
    deployments = deployments or []
    scores = {key: 0.0 for key in TITLES if key != "unresolved"}
    support: dict[str, list[str]] = {key: [] for key in scores}
    sources: dict[str, set[str]] = {key: set() for key in scores}
    evidence: list[dict[str, Any]] = []

    def add(key: str, evidence_id: str, source: str, weight: float) -> None:
        scores[key] += weight
        support[key].append(evidence_id)
        sources[key].add(source)

    # Metrics are measurements, not explanations. Keep only anomalous evidence
    # to avoid attaching distracting walls of normal CPU/memory readings.
    probes = (
        ("secret_ready", lambda v: v == 0, "external_secret_store", 2.4),
        ("memory_pct", lambda v: v >= 87, "oomkill", 2.3),
        ("restart_delta", lambda v: v >= 2, "crashloop", 1.9),
        ("latency_ms", lambda v: v >= 500, "upstream_timeout", 2.2),
        ("error_rate", lambda v: v >= .08, "upstream_timeout", .35),
    )
    for field, predicate, key, weight in probes:
        if field in metrics and metrics[field] is not None and predicate(float(metrics[field])):
            eid = f"metric:{field}"
            evidence.append({"id": eid, "source": "metric", "field": field, "value": round(float(metrics[field]), 4)})
            add(key, eid, "metric", weight)

    # Events and logs are separate sources; each has its own stable ID.
    event_rules = (
        ("external_secret_store", ("updatefailed", "clustersecretstore", "secretstore"), 3.4),
        ("oomkill", ("oomkilled", "memory limit exceeded"), 3.6),
        ("crashloop", ("backoff", "crashloopbackoff"), 3.3),
        ("upstream_timeout", ("upstreamtimeout", "gateway timed out"), 3.2),
    )
    log_rules = (
        ("external_secret_store", ("secret store", "provider authentication", "failed to refresh secret"), 2.1),
        ("oomkill", ("out of memory", "memory allocation failed", "heap exhausted"), 2.2),
        ("crashloop", ("startup failed", "probe failed", "unhandled startup"), 2.0),
        ("upstream_timeout", ("upstream timeout", "connection timed out", "gateway timeout"), 2.0),
    )
    for idx, event in enumerate(events[-12:]):
        eid = f"event:{idx}"
        reason = str(event.get("reason", ""))[:100]
        message = str(event.get("message", ""))[:280]
        evidence.append({"id": eid, "source": "event", "reason": reason,
                         "message": message, "timestamp": event.get("timestamp")})
        for key, terms, weight in event_rules:
            if _matches(reason + " " + message, terms):
                add(key, eid, "event", weight)
    for idx, log in enumerate(logs[-12:]):
        eid = f"log:{idx}"
        message = str(log.get("message", ""))[:280]
        evidence.append({"id": eid, "source": "log", "level": str(log.get("level", "INFO"))[:16],
                         "message": message, "timestamp": log.get("timestamp")})
        for key, terms, weight in log_rules:
            if _matches(message, terms):
                add(key, eid, "log", weight)

    # Deployment events are independent context: a new rollout can be incidental.
    # They are never sufficient to move a hypothesis up the rankings.
    for idx, change in enumerate(deployments[-5:]):
        evidence.append({"id": f"deploy:{idx}", "source": "deployment",
                         "version": str(change.get("version", ""))[:50],
                         "action": str(change.get("action", ""))[:60],
                         "timestamp": change.get("timestamp"),
                         "note": "Temporal context only; not proof of causality."})

    ranked = sorted(scores, key=lambda key: (-scores[key], key))
    hypotheses = [
        {"key": key, "title": TITLES[key], "score": round(scores[key], 2),
         "sources": sorted(sources[key]), "evidence_ids": list(dict.fromkeys(support[key])),
         "why": f"Supported by {', '.join(sorted(sources[key])) or 'no independent sources'}."}
        for key in ranked if scores[key] > 0
    ]
    leading = hypotheses[0] if hypotheses else None
    enough = leading is not None and leading["score"] >= 3.5 and len(leading["sources"]) >= 2
    if not enough:
        if not evidence and not detection.get("is_anomaly") and not detection.get("rules"):
            return {"status": "healthy", "primary": None, "hypotheses": [], "evidence": [],
                    "runbook": [], "runbook_matches": [], "note": "No abnormal evidence observed."}
        primary = {"key": "unresolved", "title": TITLES["unresolved"], "score": 0,
                   "confidence": .25, "evidence_ids": [], "sources": [],
                   "why": "Insufficient independent evidence to identify a root cause."}
    else:
        primary = {**leading, "confidence": min(.95, round(leading["score"] / 12, 2))}
    # A bounded, offline lexical search provides auditable document citations.
    # Avoid indexing arbitrary incident text as a filesystem path.
    if retriever is None:
        retriever = RunbookIndex()
    relevant = [h["title"] for h in hypotheses[:2]]
    query = (primary["key"].replace("_", " ") + " " + " ".join(relevant) + " " +
             " ".join(str(e.get("reason", "")) + " " + str(e.get("message", "")) for e in evidence[:12]))[:3000]
    matches = retriever.search(query, top_k=3)
    # Make sure the primary checklist's source appears even on a low lexical score.
    preferred = next((d for d in retriever.documents if d.key == primary["key"]), None)
    if preferred and not any(m["key"] == preferred.key for m in matches):
        matches.insert(0, {"key": preferred.key, "title": preferred.title, "citation": preferred.citation,
                           "score": 0.0, "steps": list(preferred.steps[:5])})
        matches = matches[:3]
    runbook = (next((m["steps"] for m in matches if m["key"] == primary["key"]), []) or
               (matches[0]["steps"] if matches else []))
    return {"status": "investigating", "primary": primary, "hypotheses": hypotheses[:4],
            "evidence": evidence, "runbook": runbook, "runbook_matches": matches,
            "note": "Ranking scores are heuristics, not calibrated probabilities. Evidence does not prove causality. No actions were executed."}
