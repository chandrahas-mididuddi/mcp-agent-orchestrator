"""FastAPI service for the orchestrator."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .orchestrator import Orchestrator


class RunRequest(BaseModel):
    goal: str


class ApproveRequest(BaseModel):
    approved: bool
    reviewer: str = "human"


def create_app(orchestrator: Orchestrator | None = None) -> FastAPI:
    orch = orchestrator or Orchestrator()
    app = FastAPI(title="mcp-agent-orchestrator", version="0.1.0")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "tools": [t["name"] for t in orch.tool_server.list_tools()]}

    @app.post("/v1/runs")
    def start_run(payload: RunRequest) -> dict:
        return orch.run(payload.goal)

    @app.get("/v1/runs/{run_id}")
    def get_run(run_id: str) -> dict:
        snapshot = orch.get_run(run_id)
        if snapshot is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        return snapshot

    @app.post("/v1/runs/{run_id}/approve")
    def approve_run(run_id: str, payload: ApproveRequest) -> dict:
        try:
            return orch.resume(run_id, payload.approved, payload.reviewer)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

    @app.get("/v1/runs/{run_id}/trace")
    def get_trace(run_id: str) -> dict:
        snapshot = orch.get_run(run_id)
        if snapshot is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        return {"run_id": run_id, "events": snapshot["events"]}

    return app


app = create_app()
