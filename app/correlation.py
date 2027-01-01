"""V0.6 synthetic signal fabric: correlate, deduplicate, triage and audit.

No cluster/network/exec access. Each incoming record is validated by Pydantic,
assigned a server timestamp, grouped by an explicit synthetic correlation key
*and* the documented service graph. A shared trace is not proof of root cause.

Ingest transport retries (event_id) are idempotent and DO NOT inflate counts.
Repeated alert firings within a time window DO count as noisy duplicates.

Operator decisions and raw synthetic signal payloads are saved to an optional
SQLite WAL ledger; group snapshots can be recovered after process restart.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from collections import Counter, OrderedDict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from prometheus_client import CollectorRegistry, Gauge, generate_latest

from .priority import DEFAULT_CONTEXT, LEVELS, assess_priority, RESPONSE_TARGET_MINUTES
from .retrieval import RunbookIndex

ROOT = Path(__file__).resolve().parent
POLICY = json.loads((ROOT / "policy_v06.json").read_text(encoding="utf-8"))
# Graph edge: service -> direct dependencies. All services are fictional.
SERVICES = POLICY["services"]
KINDS = tuple(POLICY["signal_kinds"])


class SignalMetrics(BaseModel):
    """Unknown metrics stay absent; missing != measured healthy."""
    model_config = ConfigDict(extra="forbid")
    error_rate: float | None = Field(default=None, ge=0, le=1, strict=True)
    ready_pods: float | None = Field(default=None, ge=0, le=5, strict=True)
    latency_ms: float | None = Field(default=None, ge=0, le=120000, strict=True)


class SyntheticSignal(BaseModel):
    """Allowlisted *fictional* signal. No arbitrary messages or remote URLs."""
    model_config = ConfigDict(extra="forbid")
    source: Literal["synthetic"] = "synthetic"
    service: Literal["frontend", "gateway", "payments", "catalog", "database"]
    kind: Literal["cpu_high", "error_spike", "upstream_timeout", "pod_unready", "db_connection"]
    correlation_key: str | None = Field(default=None, min_length=3, max_length=48, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")
    event_id: str | None = Field(default=None, min_length=6, max_length=80, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")
    metrics: SignalMetrics = Field(default_factory=SignalMetrics)
    affected_users_pct: float | None = Field(default=None, ge=0, le=100, strict=True)
    security_impact: StrictBool = False
    data_integrity_risk: StrictBool = False
    environment: Literal["sandbox", "production"] = "sandbox"  # production = what-if label

    @field_validator("affected_users_pct", mode="before")
    @classmethod
    def reject_bool_pct(cls, value):
        if isinstance(value, bool):
            raise ValueError("Boolean is not a user percentage")
        return value


def timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def dependencies(service: str) -> set[str]:
    """All transitive dependencies, with cycle avoidance."""
    visited: set[str] = set()
    stack = list(SERVICES[service]["depends_on"])
    while stack:
        item = stack.pop()
        if item not in visited:
            visited.add(item)
            stack.extend(SERVICES[item]["depends_on"])
    return visited


def related_services(left: str, right: str) -> bool:
    return left == right or left in dependencies(right) or right in dependencies(left)


def possible_dependents(service: str) -> list[str]:
    """Potential downstream exposure, NOT observed users or verified impact."""
    return sorted(name for name in SERVICES if service in dependencies(name))


class SQLiteLedger:
    """Small local audit ledger with crash-recoverable incident snapshots.

    SQLite file is a local demo volume. Do not put client secrets into records.
    All statements use parameters; no string-composed SQL.
    """
    def __init__(self, path: str):
        filepath = Path(path)
        filepath.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(filepath), check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=5000")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS snapshots (
                group_id TEXT PRIMARY KEY, updated_at TEXT NOT NULL, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS ledger (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
                action TEXT NOT NULL, group_id TEXT NOT NULL, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS idem (
                event_id TEXT PRIMARY KEY, group_id TEXT NOT NULL);
        """)
        self.db.commit()

    def restore(self) -> tuple[list[dict], OrderedDict[str, str], Counter]:
        rows = self.db.execute("SELECT data FROM snapshots ORDER BY updated_at DESC LIMIT 100").fetchall()
        groups = [json.loads(item[0]) for item in reversed(rows)]
        keys = OrderedDict(self.db.execute("SELECT event_id, group_id FROM idem ORDER BY rowid DESC LIMIT 1000").fetchall()[::-1])
        actions = Counter(dict(self.db.execute("SELECT action, COUNT(*) FROM ledger GROUP BY action").fetchall()))
        return groups, keys, actions

    def save(self, group: dict, action: str, payload: dict, event_id: str | None = None) -> None:
        """Snapshot and audit row commit together; idempotency recorded in same txn."""
        serialized = json.dumps(group, ensure_ascii=False, sort_keys=True)
        with self.db:
            self.db.execute("INSERT INTO snapshots(group_id, updated_at, data) VALUES(?,?,?) "
                            "ON CONFLICT(group_id) DO UPDATE SET updated_at=excluded.updated_at, data=excluded.data",
                            (group["id"], group["updated_at"], serialized))
            self.db.execute("INSERT INTO ledger(at, action, group_id, payload) VALUES(?,?,?,?)",
                            (group["updated_at"], action, group["id"], json.dumps(payload, ensure_ascii=False, sort_keys=True)))
            if event_id:
                self.db.execute("INSERT INTO idem(event_id, group_id) VALUES(?,?)", (event_id, group["id"]))
            self.db.execute("DELETE FROM snapshots WHERE group_id NOT IN (SELECT group_id FROM snapshots ORDER BY updated_at DESC LIMIT 100)")
            self.db.execute("DELETE FROM idem WHERE event_id NOT IN (SELECT event_id FROM idem ORDER BY rowid DESC LIMIT 1000)")
            self.db.execute("DELETE FROM ledger WHERE seq NOT IN (SELECT seq FROM ledger ORDER BY seq DESC LIMIT 5000)")

    def recent(self, limit: int = 30) -> list[dict]:
        rows = self.db.execute("SELECT seq,at,action,group_id,payload FROM ledger ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
        return [{"seq": seq, "at": at, "action": action, "group_id": group_id,
                 "payload": json.loads(payload)} for seq, at, action, group_id, payload in rows]


class CorrelationEngine:
    """In-memory state machine; optional durable SQLite snapshots and audit.

    One RLock guards state + SQLite connection. Clock injection makes time-window
    and auto-unsnooze behavior testable without sleeping.
    """
    def __init__(self, *, clock: Callable[[], datetime] | None = None, db_path: str | None = None):
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.lock = threading.RLock()
        self.groups: deque[dict] = deque(maxlen=100)
        self.keys: OrderedDict[str, str] = OrderedDict()
        self.counts = Counter()
        self.runbooks = RunbookIndex()  # Read-only TF-IDF; initialized once per process.
        self.db = SQLiteLedger(db_path) if db_path else None
        if self.db:
            groups, keys, actions = self.db.restore()
            self.groups.extend(groups)
            self.keys.update(keys)
            self.counts.update(actions)

    def _now(self) -> datetime:
        now = self.clock()
        if now.tzinfo is None:
            raise ValueError("Clock must be timezone aware")
        return now.astimezone(timezone.utc)

    def _find(self, group_id: str) -> dict | None:
        return next((g for g in self.groups if g["id"] == group_id), None)

    def _audit(self, group: dict, action: str, details: dict, *, event_id: str | None = None) -> None:
        group["audit"].append({"at": group["updated_at"], "action": action, "details": details})
        group["audit"] = group["audit"][-80:]
        if self.db:
            self.db.save(group, action, details, event_id=event_id)
        self.counts[action] += 1

    def _expire_snoozes(self, now: datetime) -> None:
        for g in self.groups:
            if g["state"] != "resolved" and g["snoozed_until"] and datetime.fromisoformat(g["snoozed_until"]) <= now:
                g["snoozed_until"] = None
                g["updated_at"] = timestamp(now)
                self._audit(g, "snooze_expired", {})

    def _find_group(self, alert: dict, now: datetime) -> dict | None:
        for group in reversed(self.groups):
            if group["state"] == "resolved":
                continue
            if (now - datetime.fromisoformat(group["last_signal_at"])).total_seconds() > POLICY["correlation_window_seconds"]:
                continue
            # Absolute cap: a reused trace cannot keep one group open forever.
            if (now - datetime.fromisoformat(group["created_at"])).total_seconds() > POLICY["max_episode_seconds"]:
                continue
            if alert["correlation_key"]:
                if group["correlation_key"] != alert["correlation_key"]:
                    continue
                if not any(related_services(alert["service"], svc) for svc in group["observed_services"]):
                    continue
            else:
                if group["correlation_key"] is not None:
                    continue
                if not any(s["service"] == alert["service"] and s["kind"] == alert["kind"] for s in group["signals"]):
                    continue
            return group
        return None

    def _recalculate(self, group: dict) -> None:
        """Priority = maximum individual assessed urgency; no averaging P0 away."""
        outcomes: list[tuple[dict, dict]] = []
        for signal in group["signals"]:
            context = {**DEFAULT_CONTEXT, "service_tier": SERVICES[signal["service"]]["tier"],
                       "environment": signal["environment"],
                       "affected_users_pct": signal["affected_users_pct"],
                       "security_impact": signal["security_impact"],
                       "data_integrity_risk": signal["data_integrity_risk"]}
            context.update(group["impact_override"])
            result = assess_priority(signal["metrics"], context)
            outcomes.append((signal, result))
        signal, assessment = min(outcomes, key=lambda pair: (LEVELS.index(pair[1]["level"]), -pair[1]["score"]))
        current_level = assessment["level"]
        old = group.get("priority") or {}
        prior_peak = old.get("peak_auto_level")
        # Peak priority latching prevents a transient good metric from silently
        # downgrading an open incident. Resolution starts a *new* episode.
        peak_level = (min((prior_peak, current_level), key=LEVELS.index)
                      if prior_peak in LEVELS else current_level)
        override = group["priority_override"]
        # P0 safety wins even if an older override requested lower urgency.
        effective_level = peak_level if peak_level == "P0" else override["level"] if override else peak_level
        group["priority"] = {
            "level": effective_level,
            "auto_level": peak_level,
            "current_auto_level": current_level,
            "peak_auto_level": peak_level,
            "score": assessment["score"],
            "peak_score": max(assessment["score"], old.get("peak_score", 0)),
            "source_signal": signal["id"],
            "hard_gate": assessment["hard_gate"] or old.get("hard_gate"),
            "needs_review": any(outcome["needs_review"] for _, outcome in outcomes),
            "missing_inputs": sorted(set(x for _, outcome in outcomes for x in outcome["missing_inputs"])),
            "signals": assessment["signals"],
            "response_target_minutes": RESPONSE_TARGET_MINUTES[effective_level],
            "override": dict(override) if override else None,
            "note": "Peak urgency latched until resolution; current score is heuristic, not SLA or probability.",
        }
        if group["snoozed_until"] and (group["priority"]["level"] == "P0" or peak_level == "P0"):
            group["snoozed_until"] = None
            group["unsnoozed_by_p0"] = True

    def _infer_topology(self, group: dict) -> None:
        """Candidate requires downstream corroboration; never returns confirmed RCA."""
        services = set(group["observed_services"])
        candidates = []
        for service in services:
            supported = sorted(consumer for consumer in services if consumer != service and service in dependencies(consumer))
            if supported:
                signals = [s["id"] for s in group["signals"] if s["service"] == service or s["service"] in supported]
                candidates.append((len(supported), service, supported, signals))
        if not candidates:
            group["root_candidate"] = {"status": "unresolved", "service": None,
                                       "reason": "No corroborated upstream observation."}
        else:
            candidates.sort(reverse=True)
            winning = candidates[0]
            if len(candidates) > 1 and candidates[1][0] == winning[0]:
                group["root_candidate"] = {"status": "unresolved", "service": None,
                                           "reason": "Ambiguous upstream candidates share equal coverage."}
            else:
                group["root_candidate"] = {"status": "hypothesis", "service": winning[1],
                                           "observed_downstream": winning[2], "evidence_ids": winning[3],
                                           "reason": "Topology-linked co-occurrence, not causal proof."}
        potential = set()
        for service in services:
            potential.update(possible_dependents(service))
        group["possible_downstream_services"] = sorted(potential - services)
        keywords = {
            "db_connection": "backend upstream connection timeout database",
            "upstream_timeout": "upstream timeout backend connection",
            "error_spike": "application errors crashloop timeout",
            "pod_unready": "Kubernetes pod readiness crashloop",
            "cpu_high": "performance memory CPU OOMKilled",
        }
        query = " ".join(keywords[signal["kind"]] for signal in group["signals"])
        group["runbook_matches"] = self.runbooks.search(query, top_k=3)

    def ingest(self, value: SyntheticSignal | dict) -> dict:
        """Return group snapshot plus handling flags, never execute user input."""
        alert = SyntheticSignal.model_validate(value).model_dump(mode="json")
        with self.lock:
            now = self._now()
            self._expire_snoozes(now)
            event_id = alert.get("event_id")
            if event_id and event_id in self.keys:
                prev = self._find(self.keys[event_id])
                if prev:
                    return {"group": json.loads(json.dumps(prev)), "idempotent_replay": True, "deduplicated": False}
                # Key associated with expired group; still reject retries rather than inventing an alert.
                return {"group": None, "idempotent_replay": True, "deduplicated": False}
            group = self._find_group(alert, now)
            new_group = group is None
            if new_group:
                if len(self.groups) == self.groups.maxlen:
                    disposable = next((g for g in self.groups if g["state"] == "resolved"), None)
                    if disposable is None:
                        raise ValueError("Correlation capacity reached: resolve a group before ingesting more")
                    self.groups.remove(disposable)
                group = {"id": str(uuid4()), "correlation_key": alert["correlation_key"],
                         "created_at": timestamp(now), "updated_at": timestamp(now), "last_signal_at": timestamp(now),
                         "state": "active", "acknowledged": False, "snoozed_until": None,
                         "signals": [], "observed_services": [], "possible_downstream_services": [],
                         "total_firings": 0, "deduplicated_firings": 0,
                         "impact_override": {}, "priority_override": None,
                         "priority": {}, "root_candidate": {}, "audit": [], "feedback": None}
                self.groups.append(group)
            group["updated_at"] = timestamp(now)
            group["last_signal_at"] = timestamp(now)
            fingerprint = f'{alert["service"]}:{alert["kind"]}'
            previous = next((item for item in group["signals"] if item["fingerprint"] == fingerprint
                             and (now - datetime.fromisoformat(item["last_seen_at"])).total_seconds() <= POLICY["dedup_window_seconds"]), None)
            group["total_firings"] += 1
            if previous:
                previous["count"] += 1
                previous["last_seen_at"] = timestamp(now)
                # Fresh observed numbers replace stale metrics before triage re-calculation.
                previous.update(metrics=alert["metrics"], affected_users_pct=alert["affected_users_pct"],
                                security_impact=alert["security_impact"],
                                data_integrity_risk=alert["data_integrity_risk"], environment=alert["environment"])
                group["deduplicated_firings"] += 1
                action = "alert_deduplicated"
            else:
                record = {"id": f'signal:{len(group["signals"])+1}', "fingerprint": fingerprint,
                          "service": alert["service"], "kind": alert["kind"],
                          "metrics": alert["metrics"], "affected_users_pct": alert["affected_users_pct"],
                          "security_impact": alert["security_impact"],
                          "data_integrity_risk": alert["data_integrity_risk"],
                          "environment": alert["environment"], "count": 1,
                          "first_seen_at": timestamp(now), "last_seen_at": timestamp(now)}
                group["signals"].append(record)
                if alert["service"] not in group["observed_services"]:
                    group["observed_services"].append(alert["service"])
                action = "group_created" if new_group else "signal_added"
            self._infer_topology(group)
            self._recalculate(group)
            if event_id:
                self.keys[event_id] = group["id"]
                while len(self.keys) > 1000:
                    self.keys.popitem(last=False)
            details = {"service": alert["service"], "kind": alert["kind"], "source": "synthetic",
                       "event_id": event_id, "deduplicated": bool(previous),
                       "auto_priority": group["priority"]["auto_level"]}
            self._audit(group, action, details, event_id=event_id)
            if group.get("unsnoozed_by_p0"):
                group.pop("unsnoozed_by_p0", None)
                self._audit(group, "p0_unsnoozed", {"reason": "Effective P0 cannot remain snoozed"})
            return {"group": json.loads(json.dumps(group)), "idempotent_replay": False,
                    "deduplicated": bool(previous)}

    @staticmethod
    def _reason(reason: str) -> None:
        if not isinstance(reason, str) or not 10 <= len(reason.strip()) <= 300:
            raise ValueError("Operator reason must be 10..300 characters")

    def _mutate(self, group_id: str, action: str, apply: Callable[[dict, datetime], dict]) -> dict | None:
        with self.lock:
            now = self._now()
            self._expire_snoozes(now)
            group = self._find(group_id)
            if group is None:
                return None
            details = apply(group, now)
            group["updated_at"] = timestamp(now)
            self._audit(group, action, details)
            if group.pop("unsnoozed_by_p0", False):
                self._audit(group, "p0_unsnoozed", {"reason": "P0 cannot be suppressed"})
            return json.loads(json.dumps(group))

    def acknowledge(self, group_id: str, reason: str) -> dict | None:
        self._reason(reason)
        def apply(group: dict, _now: datetime) -> dict:
            if group["state"] == "resolved":
                raise ValueError("Resolved groups cannot be acknowledged")
            group["acknowledged"] = True
            return {"reason": reason}
        return self._mutate(group_id, "acknowledged", apply)

    def snooze(self, group_id: str, minutes: int, reason: str) -> dict | None:
        self._reason(reason)
        def apply(group: dict, now: datetime) -> dict:
            if group["state"] == "resolved":
                raise ValueError("Cannot snooze resolved group")
            if group["priority"]["level"] == "P0" or group["priority"]["auto_level"] == "P0":
                raise ValueError("P0 cannot be snoozed")
            group["snoozed_until"] = timestamp(now + timedelta(minutes=minutes))
            return {"minutes": minutes, "reason": reason}
        if type(minutes) is not int or not 5 <= minutes <= 60:
            raise ValueError("Snooze must be 5..60 minutes")
        return self._mutate(group_id, "snoozed", apply)

    def resolve(self, group_id: str, reason: str) -> dict | None:
        self._reason(reason)
        def apply(group: dict, _now: datetime) -> dict:
            if group["state"] == "resolved":
                raise ValueError("Already resolved")
            group["state"] = "resolved"
            group["snoozed_until"] = None
            return {"reason": reason}
        return self._mutate(group_id, "resolved", apply)

    def impact(self, group_id: str, updates: dict) -> dict | None:
        from .priority import ENVIRONMENTS, TIERS
        allowed = {"environment", "service_tier", "affected_users_pct", "security_impact", "data_integrity_risk"}
        if not updates or set(updates) - allowed:
            raise ValueError("Invalid impact fields")
        # Validate raw (without casting 0/False) even if not called from API.
        for key, v in updates.items():
            if key == "environment" and v not in ENVIRONMENTS:
                raise ValueError("Invalid environment")
            if key == "service_tier" and v not in TIERS:
                raise ValueError("Invalid service tier")
            if key == "affected_users_pct" and (v is not None and (type(v) not in (int, float) or not 0 <= v <= 100)):
                raise ValueError("Invalid percentage")
            if key in ("security_impact", "data_integrity_risk") and type(v) is not bool:
                raise ValueError("Invalid risk flag")
        def apply(group: dict, _now: datetime) -> dict:
            group["impact_override"].update(updates)
            self._recalculate(group)
            return {"changed_fields": sorted(updates)}
        return self._mutate(group_id, "impact_updated", apply)

    def override_priority(self, group_id: str, level: str, reason: str) -> dict | None:
        self._reason(reason)
        if level not in LEVELS:
            raise ValueError("Invalid priority")
        def apply(group: dict, now: datetime) -> dict:
            if group["priority"]["auto_level"] == "P0" and level != "P0":
                raise ValueError("Automatic P0 safety gate cannot be overridden downward")
            group["priority_override"] = {"level": level, "reason": reason, "at": timestamp(now),
                                          "actor": "demo-operator"}
            self._recalculate(group)
            return {"level": level, "reason": reason}
        return self._mutate(group_id, "priority_overridden", apply)

    def clear_priority_override(self, group_id: str, reason: str) -> dict | None:
        self._reason(reason)
        def apply(group: dict, _now: datetime) -> dict:
            group["priority_override"] = None
            self._recalculate(group)
            return {"reason": reason}
        return self._mutate(group_id, "priority_override_cleared", apply)

    def feedback(self, group_id: str, outcome: str, root_service: str | None, reason: str) -> dict | None:
        self._reason(reason)
        if outcome not in ("true_positive", "false_positive", "unknown"):
            raise ValueError("Invalid feedback outcome")
        if root_service is not None and root_service not in SERVICES:
            raise ValueError("Unknown root service")
        def apply(group: dict, now: datetime) -> dict:
            group["feedback"] = {"outcome": outcome, "root_service": root_service,
                                 "reason": reason, "at": timestamp(now), "actor": "demo-operator"}
            return {"outcome": outcome, "root_service": root_service, "reason": reason}
        return self._mutate(group_id, "feedback_recorded", apply)

    def get(self, group_id: str) -> dict | None:
        with self.lock:
            self._expire_snoozes(self._now())
            group = self._find(group_id)
            return json.loads(json.dumps(group)) if group else None

    def queue(self, *, state: str = "all") -> list[dict]:
        with self.lock:
            self._expire_snoozes(self._now())
            groups = [g for g in self.groups if state == "all" or g["state"] == state]
            groups.sort(key=lambda g: (g["state"] == "resolved", g["snoozed_until"] is not None,
                                       LEVELS.index(g["priority"]["level"]), -datetime.fromisoformat(g["updated_at"]).timestamp()))
            return [{"id": g["id"], "state": g["state"], "priority": g["priority"],
                     "observed_services": g["observed_services"], "total_firings": g["total_firings"],
                     "deduplicated_firings": g["deduplicated_firings"],
                     "correlation_key": g["correlation_key"], "acknowledged": g["acknowledged"],
                     "snoozed_until": g["snoozed_until"], "root_candidate": g["root_candidate"],
                     "updated_at": g["updated_at"]} for g in groups]

    def stats(self) -> dict:
        with self.lock:
            self._expire_snoozes(self._now())
            groups = list(self.groups)
            return {"active_groups": sum(g["state"] != "resolved" for g in groups),
                    "resolved_groups": sum(g["state"] == "resolved" for g in groups),
                    "stored_groups": len(groups), "raw_firings": sum(g["total_firings"] for g in groups),
                    "deduplicated_firings": sum(g["deduplicated_firings"] for g in groups),
                    "unique_signals": sum(len(g["signals"]) for g in groups),
                    "action_counts": dict(self.counts),
                    "storage": "sqlite-wal" if self.db else "memory-only"}

    def evaluation(self) -> dict:
        """Use *operator-entered* labels, never pretend these are ground truth.

        Null accuracy when no confirmed true-positive root labels are available.
        False-positive outcomes are counted separately from RCA root accuracy.
        """
        with self.lock:
            labeled = [g for g in self.groups if g.get("feedback")]
            accepted = [g for g in labeled if g["feedback"]["outcome"] == "true_positive"
                        and g["feedback"]["root_service"] is not None]
            correct = sum(g["root_candidate"].get("service") == g["feedback"]["root_service"] for g in accepted)
            rows = [{"group_id": g["id"], "observed_services": sorted(g["observed_services"]),
                     "root_candidate": g["root_candidate"].get("service"),
                     "confirmed_root": g["feedback"]["root_service"],
                     "outcome": g["feedback"]["outcome"],
                     "alert_firings": g["total_firings"],
                     "dedup_firings": g["deduplicated_firings"],
                     "priority_auto": g["priority"]["auto_level"]}
                    for g in labeled]
            return {"kind": "operator_feedback_dataset", "sample_size": len(labeled),
                    "confirmed_root_count": len(accepted), "confirmed_root_matches": correct,
                    "confirmed_root_top1_accuracy": round(correct/len(accepted), 4) if accepted else None,
                    "false_positive_labels": sum(g["feedback"]["outcome"] == "false_positive" for g in labeled),
                    "rows": rows, "caveat": "Self-reported synthetic operator labels, not an independent or blind test set. "
                                              "No raw operator notes or production identifiers exported."}

    def topology(self) -> dict:
        return {"services": SERVICES, "relations": [
            {"from": service, "to": dep} for service, info in SERVICES.items() for dep in info["depends_on"]],
                "note": "Potential paths only; not a measured customer blast radius."}

    def policy(self) -> dict:
        return {**POLICY, "limitations": [
            "Synthetic-only; no ingress from real infrastructure or user identities.",
            "Same trace + dependency graph are grouping hints, not causal evidence.",
            "Risk score is heuristic; correlated group urgency takes maximum, not average.",
            "Snooze cannot suppress an effective P0; no paging or automatic remediation."]}


    def prometheus(self) -> bytes:
        """Constant-cardinality metrics for existing Prometheus scraper."""
        with self.lock:
            stats = self.stats()
            p0_count = sum(g["state"] != "resolved" and g["priority"]["level"] == "P0" for g in self.groups)
        registry = CollectorRegistry()
        for name, desc, value in [
            ("aiops_v06_active_groups", "Open synthetic correlation groups", stats["active_groups"]),
            ("aiops_v06_raw_firings", "Received synthetic alert firings", stats["raw_firings"]),
            ("aiops_v06_deduplicated_firings", "Collapsed repeated synthetic alerts", stats["deduplicated_firings"]),
            ("aiops_v06_unique_signals", "Unique synthetic signals", stats["unique_signals"]),
            ("aiops_v06_p0_active", "Active P0 correlation groups", p0_count),
        ]:
            Gauge(name, desc, registry=registry).set(value)
        return generate_latest(registry)

    def ledger(self, limit: int = 30) -> list[dict]:
        with self.lock:
            if self.db:
                return self.db.recent(limit)
            return [{"action": audit["action"], "group_id": g["id"], "at": audit["at"],
                     "payload": audit["details"]} for g in self.groups for audit in g["audit"]][-limit:][::-1]
