"""HTTP API + dashboard untuk simulasi insiden lokal.

Tidak punya koneksi cloud/kubectl. Compose mengekspos port hanya ke localhost.
Alur request dijelaskan di docs/CODE_WALKTHROUGH.md.
"""
from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .engine import SCENARIOS, TelemetryEngine
from .slm import summarize as summarize_slm

ROOT = Path(__file__).resolve().parent


class SummaryResponse(BaseModel):
    """Bentuk JSON yang konsisten untuk ringkasan SLM maupun fallback."""
    mode: str
    summary: str
    evidence_ids: list[str] = Field(default_factory=list)
    uncertainty: str = ""
    verification: str = ""


def create_app(engine: TelemetryEngine | None = None, *, start_loop: bool = True) -> FastAPI:
    """Bangun app; dependency injection `engine` memudahkan test tanpa timer."""
    instance = engine or TelemetryEngine(log_file=os.getenv("AIOPS_LOG_FILE", "/var/aiops/events.log"))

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

    app = FastAPI(title="Restuaji AIOps Demo", version="0.4.0", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(ROOT / "static" / "index.html")

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "mode": "sandbox"}

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        return Response(content=instance.metrics(), media_type="text/plain; version=0.0.4; charset=utf-8")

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

    return app


app = create_app()
