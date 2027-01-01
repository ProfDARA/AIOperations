"""V0.7 Incident Response Copilot (sandbox-only and deterministically testable).

Architecture rules:
- This module consumes only V0.6 fictional groups (never external telemetry).
- A plan is a *proposal*, not a command. No shell, kubectl, cloud SDK, or network.
- Approval is an operator acknowledgment in an unauthenticated LOCAL LAB;
  it is NOT real RBAC, a change-management approval, or identity verification.
- Every step has a fixed allowlisted action type and references observed signal IDs.
- Plans are locked to the incident evidence digest. Changes invalidate them,
  preventing an old approval from being reused against new telemetry.
- Simulation only manufactures a result object; it cannot change infrastructure.
- SQLite stores plans next to V0.6 incident snapshots when persistence is enabled.
"""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from prometheus_client import CollectorRegistry, Gauge, generate_latest

from .correlation import CorrelationEngine, SERVICES, timestamp

# Explicit allowlist: NONE of these strings is executable. Treat every action as
# an operational *description* a human may independently verify in real life.
DIAGNOSTIC_ACTIONS = {
    "scope": ("Validate alert scope", "Compare metrics and firing counts across observed services."),
    "topology": ("Check dependency topology", "Check observed dependency edges; correlation does not prove causality."),
    "runbook": ("Read offline runbook", "Inspect locally indexed references; a search hit is not a diagnosis."),
    "validate": ("Verify recovery criteria", "Define what signals would establish actual recovery."),
}
SUGGESTIONS = {
    "db_connection": ("connection_pool_review", "Review database connection-pool limits and a controlled mitigation proposal"),
    "pod_unready": ("workload_recovery_review", "Review a controlled workload recovery proposal"),
    "error_spike": ("deployment_rollback_review", "Review an application rollback proposal"),
    "upstream_timeout": ("upstream_failover_review", "Review an upstream failover proposal"),
    "cpu_high": ("capacity_review", "Review a capacity or request-limit adjustment proposal"),
}


class CopilotConflict(ValueError):
    """Conflict (HTTP 409): stale plan, invalid transition, or unsafe action."""


def evidence_digest(group: dict) -> str:
    """Stable SHA-256 over state that changes operational risk or evidence.

    Approval flags are deliberately excluded so an operator can ACK after
    drafting and still approve; an approval must check ACK *at approval time*.
    Timestamps for unchanged operator audit events are also excluded.
    """
    payload = {
        "id": group["id"], "state": group["state"],
        "signals": group["signals"], "root_candidate": group["root_candidate"],
        "priority": {k: group["priority"].get(k) for k in
                     ("level", "auto_level", "hard_gate", "score", "peak_score")},
        "impact_override": group["impact_override"],
        "priority_override": group["priority_override"],
        "feedback": group.get("feedback"),
    }
    data = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _evidence(group: dict) -> list[str]:
    return [item["id"] for item in group["signals"]]


def _steps(group: dict) -> tuple[list[dict], str, list[str]]:
    """Build fixed-shape, evidence-linked steps; unsupported RCA stays diagnose-only."""
    ids = _evidence(group)
    root = group["root_candidate"]
    candidate_ids = root.get("evidence_ids", []) if root.get("status") == "hypothesis" else []
    confirmed_ids = [i for i in candidate_ids if i in ids]
    multi_source = len({s["service"] for s in group["signals"] if s["id"] in confirmed_ids}) >= 2
    risk_flag = any(s.get("security_impact") or s.get("data_integrity_risk") for s in group["signals"])
    risk_flag = risk_flag or bool(group["impact_override"].get("security_impact")) or bool(group["impact_override"].get("data_integrity_risk"))
    safety_blocked = bool(group["priority"].get("hard_gate")) or risk_flag or group["priority"]["level"] == "P0"

    steps = []
    for key, (title, detail) in DIAGNOSTIC_ACTIONS.items():
        steps.append({"id": f"step-{len(steps) + 1}", "action": key, "kind": "read_only",
                      "title": title, "rationale": detail, "evidence_ids": ids[:10]})

    reasons = []
    if not multi_source:
        reasons.append("Root candidate is unresolved or lacks corroboration from two observed services.")
    if safety_blocked:
        reasons.append("P0/security/integrity safety gate: no change proposal is generated.")
    if not safety_blocked and multi_source:
        root_service = root.get("service")
        root_kinds = [s["kind"] for s in group["signals"] if s["service"] == root_service]
        chosen_kind = root_kinds[0] if root_kinds else group["signals"][0]["kind"]
        suggestion_code, suggestion_title = SUGGESTIONS[chosen_kind]
        steps.append({"id": f"step-{len(steps) + 1}", "action": suggestion_code,
                      "kind": "proposed_change", "title": suggestion_title,
                      "rationale": "Proposal only: human change-control review is required outside this lab.",
                      "evidence_ids": confirmed_ids[:10]})
    scope = "diagnostics_only" if len(steps) == len(DIAGNOSTIC_ACTIONS) else "diagnostics_and_proposal"
    return steps, scope, reasons


def _clean(value: Any, max_chars: int = 200) -> str:
    """Conservatively escape untrusted operator text in exported Markdown."""
    raw = str(value if value is not None else "unknown")
    raw = " ".join(raw.split())[:max_chars]
    for ch in "<>`|[]\\":
        raw = raw.replace(ch, "_")
    return raw.replace("&", "and")


class CopilotEngine:
    """Synchronized plan state machine, sharing correlation lock and local SQLite.

    Transitions: draft -> approved -> simulated/simulation_failed;
    draft/approved -> stale on evidence change. Terminal plans never execute.
    """
    def __init__(self, fabric: CorrelationEngine):
        self.fabric = fabric
        self.plans: dict[str, dict] = {}
        self.events: list[dict] = []
        if fabric.db:
            with fabric.lock:
                db = fabric.db.db
                db.execute("CREATE TABLE IF NOT EXISTS copilot_plans (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
                db.execute("CREATE TABLE IF NOT EXISTS copilot_audit (seq INTEGER PRIMARY KEY AUTOINCREMENT, "
                           "at TEXT NOT NULL, plan_id TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL)")
                db.commit()
                for (raw,) in db.execute("SELECT data FROM copilot_plans ORDER BY rowid DESC LIMIT 300"):
                    plan = json.loads(raw)
                    self.plans[plan["id"]] = plan
                for at, pid, action, detail in db.execute(
                        "SELECT at,plan_id,action,detail FROM copilot_audit ORDER BY seq DESC LIMIT 100"):
                    self.events.append({"at": at, "plan_id": pid, "action": action, "detail": json.loads(detail)})
                self.events.reverse()

    def _now(self) -> str:
        return timestamp(self.fabric._now())

    def _record(self, plan: dict, action: str, detail: dict) -> None:
        """Atomically store plan and corresponding audit row if SQLite is enabled."""
        plan["updated_at"] = self._now()
        plan["revision"] += 1
        event = {"at": plan["updated_at"], "plan_id": plan["id"],
                 "action": action, "detail": detail}
        if self.fabric.db:
            db = self.fabric.db.db
            with db:
                db.execute("INSERT INTO copilot_plans(id,data) VALUES(?,?) ON CONFLICT(id) "
                           "DO UPDATE SET data=excluded.data", (plan["id"], json.dumps(plan, sort_keys=True)))
                db.execute("INSERT INTO copilot_audit(at,plan_id,action,detail) VALUES(?,?,?,?)",
                           (event["at"], plan["id"], action, json.dumps(detail, sort_keys=True)))
        self.events.append(event)
        self.events = self.events[-300:]

    def _find_live_group(self, group_id: str) -> dict:
        group = self.fabric._find(group_id)
        if not group:
            raise KeyError("Synthetic incident group not found")
        return group

    def _refresh(self, plan: dict) -> None:
        """Staleness is checked on every read AND before any transition."""
        if plan["status"] not in ("draft", "approved"):
            return
        current = self.fabric._find(plan["group_id"])
        if current is None or evidence_digest(current) != plan["evidence_digest"]:
            plan["status"] = "stale"
            plan["approval"] = None
            self._record(plan, "plan_stale", {"reason": "Evidence, incident state, or priority changed"})

    def prepare(self, group_id: str) -> dict:
        with self.fabric.lock:
            group = self._find_live_group(group_id)
            if group["state"] != "active":
                raise CopilotConflict("Only active synthetic groups can be planned")
            if len(self.plans) >= 300:
                raise CopilotConflict("Plan capacity exceeded; use a fresh sandbox database")
            steps, scope, blockers = _steps(group)
            now = self._now()
            plan = {
                "id": str(uuid4()), "group_id": group_id, "status": "draft",
                "created_at": now, "updated_at": now, "revision": 0,
                "evidence_digest": evidence_digest(group),
                "priority_at_creation": group["priority"]["level"],
                "root_candidate": deepcopy(group["root_candidate"]),
                "runbook_citations": [r["citation"] for r in group.get("runbook_matches", [])[:3]],
                "steps": steps, "scope": scope, "blockers": blockers,
                "approval": None, "simulation": None,
                "notice": "Sandbox plan only. No authenticated identity, production approval or executable remediation."
            }
            self.plans[plan["id"]] = plan
            self._record(plan, "plan_created", {"scope": scope, "steps": len(steps)})
            return deepcopy(plan)

    def get(self, plan_id: str) -> dict:
        with self.fabric.lock:
            if plan_id not in self.plans:
                raise KeyError("Plan not found")
            plan = self.plans[plan_id]
            self._refresh(plan)
            return deepcopy(plan)

    def list(self, group_id: str | None = None) -> list[dict]:
        with self.fabric.lock:
            selected = [p for p in self.plans.values() if group_id is None or p["group_id"] == group_id]
            for plan in selected:
                self._refresh(plan)
            return [deepcopy(p) for p in sorted(selected, key=lambda p: p["created_at"], reverse=True)][:100]

    def approve(self, plan_id: str, *, reason: str, risk_acknowledged: bool = False) -> dict:
        with self.fabric.lock:
            plan = self.get(plan_id)
            stored = self.plans[plan_id]
            if plan["status"] != "draft":
                raise CopilotConflict(f"Cannot approve plan in {plan['status']} state")
            if not isinstance(reason, str) or not 10 <= len(reason.strip()) <= 300:
                raise ValueError("Approval reason must contain 10–300 characters")
            if type(risk_acknowledged) is not bool:
                raise ValueError("risk_acknowledged must be boolean")
            group = self._find_live_group(stored["group_id"])
            if not group["acknowledged"]:
                raise CopilotConflict("Acknowledge the incident before approving a dry-run plan")
            if group["priority"]["level"] == "P0" and not risk_acknowledged:
                raise CopilotConflict("Explicit risk acknowledgment required for P0 dry-run")
            stored["status"] = "approved"
            stored["approval"] = {"reason": reason.strip(), "at": self._now(),
                                   "risk_acknowledged": risk_acknowledged,
                                   "identity": "unverified-local-demo-operator"}
            self._record(stored, "plan_approved", {"risk_acknowledged": risk_acknowledged})
            return deepcopy(stored)

    def simulate(self, plan_id: str, *, fail_step: str | None = None) -> dict:
        with self.fabric.lock:
            plan = self.get(plan_id)
            stored = self.plans[plan_id]
            if plan["status"] != "approved":
                raise CopilotConflict(f"Cannot simulate plan in {plan['status']} state")
            ids = {step["id"] for step in stored["steps"]}
            if fail_step is not None and fail_step not in ids:
                raise ValueError("fail_step must reference an existing plan step ID")
            events = []
            failed = False
            for step in stored["steps"]:
                if failed:
                    outcome = "skipped_after_injected_failure"
                elif step["id"] == fail_step:
                    outcome = "injected_failure"
                    failed = True
                else:
                    outcome = "simulated_ok"
                events.append({"step_id": step["id"], "action": step["action"],
                               "kind": step["kind"], "outcome": outcome,
                               "effect": "No infrastructure changes were executed"})
            stored["status"] = "simulation_failed" if failed else "simulated"
            stored["simulation"] = {
                "mode": "pure_dry_run", "at": self._now(), "events": events,
                "completed": not failed, "injected_failure": fail_step,
                "rollback": "NOT APPLICABLE: no changes occurred; no rollback executed.",
                "notice": "Simulation results are NOT evidence of successful remediation or recovered service."
            }
            self._record(stored, "simulation_finished", {"completed": not failed,
                                                         "injected_failure": fail_step})
            return deepcopy(stored)

    def audit(self, limit: int = 30) -> list[dict]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Limit must be 1..100")
        with self.fabric.lock:
            return deepcopy(self.events[-limit:][::-1])

    def stats(self) -> dict:
        with self.fabric.lock:
            for plan in self.plans.values():
                self._refresh(plan)
            counts = {k: sum(p["status"] == k for p in self.plans.values()) for k in
                      ("draft", "approved", "stale", "simulated", "simulation_failed")}
            return {"plans": len(self.plans), "by_status": counts,
                    "simulation_only": True, "authentication": "none-local-demo"}

    def prometheus(self) -> bytes:
        """Use bounded status labels only; never include UUID in Prometheus labels."""
        registry = CollectorRegistry()
        values = self.stats()["by_status"]
        gauge = Gauge("aiops_v07_plans", "Synthetic copilot plans by status", ["status"], registry=registry)
        for label, count in values.items():
            gauge.labels(status=label).set(count)
        return generate_latest(registry)

    def postmortem(self, group_id: str) -> str:
        """Create an honest evidence-linked Markdown DRAFT; never claim recovery.

        Only bounded structured data and scrubbed operator text are included.
        This is a download, not an LLM-generated claim of causation.
        """
        with self.fabric.lock:
            group = self._find_live_group(group_id)
            plans = [p for p in self.list(group_id)]
            priority = group["priority"]
            root = group["root_candidate"]
            lines = [
                "# Synthetic Incident Postmortem — DRAFT", "",
                "> Simulated laboratory data only. Not a production incident or a verified root-cause analysis.", "",
                f"- Group ID: `{_clean(group_id)}`",
                f"- Created UTC: {_clean(group['created_at'])}",
                f"- Last signal UTC: {_clean(group['last_signal_at'])}",
                f"- State: **{_clean(group['state'])}** (resolution is operator-declared, not independently verified)",
                f"- Priority: **{_clean(priority['level'])}** (heuristic, peak-latched)",
                f"- Alert firings: {group['total_firings']}; deduplicated: {group['deduplicated_firings']}",
                f"- Observed services: {', '.join(_clean(s) for s in group['observed_services'])}",
                "", "## Evidence timeline", "",
            ]
            for sig in group["signals"]:
                lines.append(f"- `{_clean(sig['id'])}` {_clean(sig['first_seen_at'])} — "
                             f"{_clean(sig['service'])}/{_clean(sig['kind'])}, firings={sig['count']}; "
                             f"metrics={_clean(json.dumps(sig['metrics'], sort_keys=True))}")
            lines.extend(["", "## Root-cause status", ""])
            lines.append(f"- Status: **{_clean(root.get('status', 'unresolved'))}**")
            lines.append(f"- Candidate: {_clean(root.get('service') or 'unknown')}")
            lines.append(f"- Basis: {_clean(root.get('reason', 'no supported causal proof'))}")
            if root.get("evidence_ids"):
                lines.append("- Evidence IDs: " + ", ".join(f"`{_clean(i)}`" for i in root["evidence_ids"]))
            if group.get("feedback"):
                label = group["feedback"]
                lines.append(f"- Operator label (unverified): {_clean(label.get('outcome'))}, "
                             f"confirmed root claimed={_clean(label.get('root_service'))}")
            else:
                lines.append("- Independent RCA validation: not available")
            lines.extend(["", "## Runbook references (lexical retrieval, not proof)", ""])
            for hit in group.get("runbook_matches", [])[:3]:
                lines.append(f"- {_clean(hit.get('citation'))} — {_clean(hit.get('title'))}")
            if not group.get("runbook_matches"):
                lines.append("- None found")
            lines.extend(["", "## Copilot plans and simulated decisions", ""])
            if not plans:
                lines.append("- No copilot plans were prepared")
            for plan in plans:
                lines.append(f"- `{_clean(plan['id'])}` — {_clean(plan['status'])}; "
                             f"scope={_clean(plan['scope'])}; steps={len(plan['steps'])}")
                if plan["approval"]:
                    lines.append(f"  - Demo approval: {_clean(plan['approval']['reason'])} (not identity-verified)")
                if plan["simulation"]:
                    lines.append(f"  - Simulation only: completed={plan['simulation']['completed']}; "
                                 "no infrastructure changed")
            lines.extend(["", "## Unknowns and follow-ups", "",
                          "- Topology co-occurrence is not causal proof; verify with independent evidence.",
                          "- Affected users and MTTR require actual measured data; not inferred here.",
                          "- Validate recovery independently before closing a real incident.",
                          "- Review actions and obtain organization-approved change control before any live remediation.", ""])
            return "\n".join(lines)
