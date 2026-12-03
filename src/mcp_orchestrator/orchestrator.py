"""Orchestrator: runs goals through the graph, handles approvals, traces."""

from __future__ import annotations

import uuid
from pathlib import Path

import yaml
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from .graph import build_graph
from .retry import RetryPolicy
from .tools import default_tool_server
from .trace import TraceLogger

BASE_DIR = Path(__file__).resolve().parents[2]


def load_config(path: str | Path | None = None) -> dict:
    config_path = Path(path) if path else BASE_DIR / "config" / "orchestrator.yaml"
    if not config_path.exists():
        return {}
    with open(config_path, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


class Orchestrator:
    """One orchestrator instance: tool server + graph + run bookkeeping."""

    def __init__(
        self, config_path: str | Path | None = None, trace_dir: str | Path | None = None
    ) -> None:
        self.config = load_config(config_path)
        retry_cfg = self.config.get("retry", {})
        self.retry_policy = RetryPolicy(
            max_attempts=int(retry_cfg.get("max_attempts", 3)),
            base_delay_seconds=float(retry_cfg.get("base_delay_seconds", 0.5)),
            backoff_factor=float(retry_cfg.get("backoff_factor", 2.0)),
            max_delay_seconds=float(retry_cfg.get("max_delay_seconds", 5.0)),
        )
        tools_cfg = self.config.get("tools", {})
        self.tool_server = default_tool_server(
            flaky_failures=int(tools_cfg.get("flaky_failures", 2))
        )
        self.graph = build_graph(self.tool_server, self.retry_policy).compile(
            checkpointer=MemorySaver()
        )
        self.trace_dir = Path(trace_dir) if trace_dir else BASE_DIR / "data" / "traces"
        self.trace_dir.mkdir(parents=True, exist_ok=True)

    def _config(self, run_id: str) -> dict:
        return {"configurable": {"thread_id": run_id}}

    def _snapshot(self, run_id: str) -> dict:
        snap = self.graph.get_state(self._config(run_id))
        values = dict(snap.values or {})
        pending_step = None
        for task in snap.tasks:
            for intr in task.interrupts:
                pending_step = intr.value.get("step")
        status = values.get("status", "running")
        if snap.next and pending_step is not None:
            status = "awaiting_approval"
        return {
            "run_id": run_id,
            "status": status,
            "goal": values.get("goal"),
            "plan": values.get("plan", []),
            "results": values.get("results", []),
            "events": values.get("events", []),
            "pending_step": pending_step,
        }

    def _write_trace(self, run_id: str, events: list[dict]) -> None:
        logger = TraceLogger(self.trace_dir / f"{run_id}.jsonl")
        for event in events:
            logger.record(event)

    def run(self, goal: str, run_id: str | None = None) -> dict:
        run_id = run_id or str(uuid.uuid4())
        self.graph.invoke(
            {"goal": goal, "step_index": 0, "results": [], "events": [],
             "status": "running", "pending_step": None},
            self._config(run_id),
        )
        snapshot = self._snapshot(run_id)
        self._write_trace(run_id, snapshot["events"])
        return snapshot

    def resume(self, run_id: str, approved: bool, reviewer: str = "human") -> dict:
        snapshot = self._snapshot(run_id)
        if snapshot["status"] != "awaiting_approval":
            raise ValueError(f"Run {run_id!r} is not awaiting approval (status: {snapshot['status']})")
        self.graph.invoke(
            Command(resume={"approved": approved, "reviewer": reviewer}),
            self._config(run_id),
        )
        snapshot = self._snapshot(run_id)
        self._write_trace(run_id, snapshot["events"])
        return snapshot

    def get_run(self, run_id: str) -> dict | None:
        snap = self.graph.get_state(self._config(run_id))
        if not snap.values:
            return None
        return self._snapshot(run_id)
