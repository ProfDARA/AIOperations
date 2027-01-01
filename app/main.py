"""HTTP API + dashboard untuk simulasi insiden lokal.

Tidak punya koneksi cloud/kubectl. Compose mengekspos port hanya ke localhost.
Alur request dijelaskan di docs/CODE_WALKTHROUGH.md.
"""
from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict, StrictInt, StrictBool

from .engine import SCENARIOS, TelemetryEngine
from .correlation import CorrelationEngine, SyntheticSignal
from .demo_v06 import DEMO_SCENARIOS, inject_scenario
from .copilot import CopilotEngine, CopilotConflict
from .slm import summarize as summarize_slm

ROOT = Path(__file__).resolve().parent


class SummaryResponse(BaseModel):
    """Bentuk JSON yang konsisten untuk ringkasan SLM maupun fallback."""
    mode: str
    summary: str
    evidence_ids: list[str] = Field(default_factory=list)
    uncertainty: str = ""
    verification: str = ""


class TriagePatch(BaseModel):
    """Only operator business context is mutable, not observed telemetry.

    PATCH is partial: an omitted field keeps its prior value. Explicit null is
    valid ONLY for affected_users_pct (unknown impact, not 0% impact).
    """
    model_config = ConfigDict(extra="forbid")
    environment: Literal["sandbox", "development", "staging", "production"] | None = None
    service_tier: Literal["tier0", "tier1", "tier2", "tier3"] | None = None
    affected_users_pct: float | None = Field(default=None, ge=0, le=100, strict=True)
    duration_minutes: StrictInt | None = Field(default=None, ge=0, le=10080)
    security_impact: StrictBool | None = None
    data_integrity_risk: StrictBool | None = None


class PriorityOverride(BaseModel):
    """A local operator can override the calculated level with an audit reason."""
    model_config = ConfigDict(extra="forbid")
    level: Literal["P0", "P1", "P2", "P3", "P4"]
    reason: str = Field(min_length=10, max_length=300)


class ClearOverride(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=10, max_length=300)




class _Reason(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=10, max_length=300)

class _Snooze(_Reason):
    minutes: StrictInt = Field(ge=5, le=60)

class _Feedback(_Reason):
    outcome: Literal["true_positive", "false_positive", "unknown"]
    root_service: Literal["frontend", "gateway", "payments", "catalog", "database"] | None = None

class _V07Approval(BaseModel):
    """Local operator acknowledgment only; not authenticated production approval."""
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=10, max_length=300)
    risk_acknowledged: StrictBool = False


class _V07Simulation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fail_step: str | None = Field(default=None, min_length=5, max_length=20)


class _Impact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment: Literal["sandbox", "development", "staging", "production"] | None = None
    service_tier: Literal["tier0", "tier1", "tier2", "tier3"] | None = None
    affected_users_pct: float | None = Field(default=None, strict=True, ge=0, le=100)
    security_impact: StrictBool | None = None
    data_integrity_risk: StrictBool | None = None



def create_app(engine: TelemetryEngine | None = None, *, start_loop: bool = True,
               fabric: CorrelationEngine | None = None) -> FastAPI:
    """Bangun app; dependency injection `engine` memudahkan test tanpa timer."""
    instance = engine or TelemetryEngine(log_file=os.getenv("AIOPS_LOG_FILE", "/var/aiops/events.log"))
    # Separate V0.6 correlation lab preserves all V0.5 API/behavior.
    correlator = fabric if fabric is not None else CorrelationEngine(db_path=os.getenv("AIOPS_V06_DB") or None)

    copilot = CopilotEngine(correlator)  # Same incident lock and optional local SQLite ledger.

    # Timer = generator telemetri 5 detik; bukan background worker infra production.
    async def background() -> None:
        while True:
            await asyncio.sleep(5)
            instance.tick()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        task = asyncio.create_task(background()) if start_loop else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(title="Restuaji AIOps Demo", version="0.7.0", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(ROOT / "static" / "index.html")

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "mode": "sandbox"}

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        return Response(content=instance.metrics() + correlator.prometheus() + copilot.prometheus(), media_type="text/plain; version=0.0.4; charset=utf-8")

    @app.get("/api/overview")
    def overview():
        return instance.overview()

    @app.get("/api/scenarios")
    def scenarios():
        return {"scenarios": SCENARIOS}

    # Perintah ini HANYA memutasi state simulator, tidak menjalankan kubectl.
    @app.post("/api/demo/{scenario}")
    def trigger(scenario: str):
        if scenario not in SCENARIOS:
            raise HTTPException(404, "Unknown synthetic scenario")
        return instance.inject(scenario)

    @app.get("/api/incidents")
    def list_incidents():
        return instance.list_incidents()

    # Sorted triage queue puts P0 ahead of P4 *within* active/resolved buckets.
    # This API never pages an operator or invokes a production incident system.
    @app.get("/api/triage/queue")
    def triage_queue(state: Literal["all", "active", "resolved"] = "all"):
        return instance.triage_queue(state=state)

    @app.get("/api/priority/policy")
    def priority_policy():
        return instance.priority_policy()

    @app.patch("/api/incidents/{incident_id}/triage")
    def update_triage(incident_id: str, payload: TriagePatch):
        try:
            item = instance.update_triage(incident_id, payload.model_dump(exclude_unset=True))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if item is None:
            raise HTTPException(404, "Incident not found")
        return item

    @app.post("/api/incidents/{incident_id}/priority/override")
    def override_priority(incident_id: str, payload: PriorityOverride):
        try:
            item = instance.set_override(incident_id, payload.level, payload.reason)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if item is None:
            raise HTTPException(404, "Incident not found")
        return item

    @app.post("/api/incidents/{incident_id}/priority/clear")
    def clear_priority_override(incident_id: str, payload: ClearOverride):
        try:
            item = instance.clear_override(incident_id, payload.reason)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if item is None:
            raise HTTPException(404, "Incident not found")
        return item

    @app.get("/api/incidents/{incident_id}")
    def incident(incident_id: str):
        match = instance.get_incident(incident_id)
        if match is None:
            raise HTTPException(404, "Incident not found")
        return match

    @app.get("/api/benchmark")
    def benchmark():
        """Read the frozen synthetic benchmark artifact; never recompute on GET."""
        import json
        results = ROOT.parent / "docs" / "benchmark-v04.json"
        if not results.is_file():
            raise HTTPException(503, "Frozen benchmark artifact missing")
        return json.loads(results.read_text(encoding="utf-8"))

    @app.get("/api/runbooks/search")
    def runbook_search(q: str = Query(min_length=1, max_length=300)):
        """Explore the offline index. No URL fetching or path lookup here."""
        return {"query": q, "results": instance.retriever.search(q, top_k=3)}

    # Evidence-locked structured report from a configured *local* endpoint.
    # The fallback runs deterministically with no LLM server at all.
    @app.post("/api/incidents/{incident_id}/summarize", response_model=SummaryResponse)
    async def summarize(incident_id: str):
        match = instance.get_incident(incident_id)
        if match is None:
            raise HTTPException(404, "Incident not found")
        return await summarize_slm(
            match, os.getenv("LLM_BASE_URL", "").rstrip("/"),
            os.getenv("LLM_MODEL", "").strip(),
            allow_remote=os.getenv("LLM_ALLOW_REMOTE", "0") == "1",
        )


    # ── V0.6: synthetic signal correlation and operator feedback ─────────────
    # All group IDs originate in local simulator; no production integrations.
    @app.get("/api/v06/policy")
    def correlation_policy():
        return correlator.policy()

    @app.get("/api/v06/topology")
    def topology():
        return correlator.topology()

    @app.get("/api/v06/stats")
    def correlation_stats():
        return correlator.stats()

    @app.get("/api/v06/evaluation")
    def feedback_evaluation():
        """Export anonymized *synthetic* operator labels for research."""
        return correlator.evaluation()

    @app.get("/api/v06/ledger")
    def correlation_ledger(limit: int = Query(default=30, ge=1, le=100)):
        return correlator.ledger(limit)

    @app.get("/api/v06/benchmark")
    def v06_benchmark():
        import json
        report = ROOT.parent / "docs" / "benchmark-v06.json"
        if not report.is_file():
            raise HTTPException(503, "V0.6 synthetic evaluation artifact is missing")
        return json.loads(report.read_text(encoding="utf-8"))

    @app.get("/api/v06/queue")
    def correlation_queue(state: Literal["all", "active", "resolved"] = "all"):
        return correlator.queue(state=state)

    @app.get("/api/v06/groups/{group_id}")
    def correlation_detail(group_id: str):
        item = correlator.get(group_id)
        if item is None:
            raise HTTPException(404, "Synthetic group not found")
        return item

    @app.post("/api/v06/signals")
    def synthetic_signal(payload: SyntheticSignal):
        # Internal validation is repeated in the state machine for CLI callers.
        try:
            return correlator.ingest(payload)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/v06/demo/{scenario}")
    def correlation_demo(scenario: str):
        if scenario not in DEMO_SCENARIOS:
            raise HTTPException(404, "Unknown synthetic scenario")
        try:
            return inject_scenario(correlator, scenario)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    def mutate_or_404(callback, *args):
        try:
            item = callback(*args)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if item is None:
            raise HTTPException(404, "Synthetic group not found")
        return item

    @app.post("/api/v06/groups/{group_id}/ack")
    def correlation_ack(group_id: str, payload: _Reason):
        return mutate_or_404(correlator.acknowledge, group_id, payload.reason)

    @app.post("/api/v06/groups/{group_id}/snooze")
    def correlation_snooze(group_id: str, payload: _Snooze):
        return mutate_or_404(correlator.snooze, group_id, payload.minutes, payload.reason)

    @app.post("/api/v06/groups/{group_id}/resolve")
    def correlation_resolve(group_id: str, payload: _Reason):
        return mutate_or_404(correlator.resolve, group_id, payload.reason)

    @app.patch("/api/v06/groups/{group_id}/impact")
    def correlation_impact(group_id: str, payload: _Impact):
        return mutate_or_404(correlator.impact, group_id, payload.model_dump(exclude_unset=True))

    @app.post("/api/v06/groups/{group_id}/priority/override")
    def correlation_override(group_id: str, payload: PriorityOverride):
        return mutate_or_404(correlator.override_priority, group_id, payload.level, payload.reason)

    @app.post("/api/v06/groups/{group_id}/priority/clear")
    def correlation_clear(group_id: str, payload: _Reason):
        return mutate_or_404(correlator.clear_priority_override, group_id, payload.reason)

    @app.post("/api/v06/groups/{group_id}/feedback")
    def correlation_feedback(group_id: str, payload: _Feedback):
        return mutate_or_404(correlator.feedback, group_id, payload.outcome,
                             payload.root_service, payload.reason)

    # ── V0.7: frozen-evidence response plans + pure dry-run simulator ─────
    # All endpoints operate ONLY on the V0.6 fictional group IDs.
    # There is intentionally no endpoint for shell/kubectl/cloud execution.
    def v07_result(callback, *args, **kwargs):
        try:
            return callback(*args, **kwargs)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except CopilotConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/v07/policy")
    def copilot_policy():
        return {"mode": "synthetic_dry_run_only", "auth": "none-local-demo",
                "requires_ack": True, "p0_requires_risk_acknowledgment": True,
                "no_real_execution": True, "stale_on_evidence_change": True,
                "allowed_diagnostic_actions": ["scope", "topology", "runbook", "validate"],
                "limits": ["No production credentials, RBAC, remote connectors, or shell commands",
                           "Operator approval here is unverified demo acknowledgment",
                           "Simulation success does not mean service recovery"]}

    @app.get("/api/v07/stats")
    def copilot_stats():
        return copilot.stats()

    @app.get("/api/v07/plans")
    def copilot_plans(group_id: str | None = Query(default=None, max_length=80)):
        return copilot.list(group_id)

    @app.get("/api/v07/audit")
    def copilot_audit(limit: int = Query(default=30, ge=1, le=100)):
        return copilot.audit(limit)

    @app.post("/api/v07/groups/{group_id}/plans")
    def copilot_prepare(group_id: str):
        return v07_result(copilot.prepare, group_id)

    @app.get("/api/v07/plans/{plan_id}")
    def copilot_detail(plan_id: str):
        return v07_result(copilot.get, plan_id)

    @app.post("/api/v07/plans/{plan_id}/approve")
    def copilot_approve(plan_id: str, payload: _V07Approval):
        return v07_result(copilot.approve, plan_id, reason=payload.reason,
                          risk_acknowledged=payload.risk_acknowledged)

    @app.post("/api/v07/plans/{plan_id}/simulate")
    def copilot_simulate(plan_id: str, payload: _V07Simulation):
        return v07_result(copilot.simulate, plan_id, fail_step=payload.fail_step)

    @app.get("/api/v07/groups/{group_id}/postmortem.md")
    def copilot_postmortem(group_id: str):
        report = v07_result(copilot.postmortem, group_id)
        # Attachment header is fixed: no untrusted user/group values in filename.
        return PlainTextResponse(report, media_type="text/markdown; charset=utf-8",
                                 headers={"Content-Disposition": "attachment; filename=synthetic-postmortem.md",
                                          "X-Content-Type-Options": "nosniff"})

    return app


app = create_app()
