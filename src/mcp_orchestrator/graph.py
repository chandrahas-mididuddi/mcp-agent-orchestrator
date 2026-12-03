"""LangGraph state machine: planner -> worker -> approval gate -> done.

- ``plan`` builds the step list from the goal.
- ``work`` executes the next low/medium-risk step via the tool server,
  with retries.
- ``approval_gate`` pauses the run with ``interrupt()`` when the next
  step is high-risk; a human resumes it with an approve/deny decision.
- ``finalize`` marks the run done and writes a summary.
"""

from __future__ import annotations

from typing import Literal

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from typing_extensions import TypedDict

from .planner import plan_goal
from .retry import RetryPolicy, call_with_retry
from .tools import ToolCallResult, ToolServer, TransientError
from .trace import new_event


class RunState(TypedDict, total=False):
    goal: str
    plan: list[dict]
    step_index: int
    results: list[dict]
    events: list[dict]
    status: str
    pending_step: dict | None


def _result_dict(result: ToolCallResult, attempts: int) -> dict:
    return {
        "tool": result.tool,
        "status": result.status,
        "output": result.output,
        "error": result.error,
        "attempts": attempts,
    }


def build_graph(tool_server: ToolServer, retry_policy: RetryPolicy) -> StateGraph:
    def plan_node(state: RunState) -> dict:
        plan = plan_goal(state["goal"])
        return {
            "plan": plan,
            "step_index": 0,
            "results": [],
            "events": [new_event("planner", "plan_created", {"steps": len(plan)})],
            "status": "running",
        }

    def work_node(state: RunState) -> dict:
        step = state["plan"][state["step_index"]]
        events = list(state.get("events", []))
        events.append(new_event("worker", "step_started", {"tool": step["tool"]}))
        try:
            result, attempts = call_with_retry(
                lambda: tool_server.call(step["tool"], step["args"]), retry_policy
            )
            result_dict = _result_dict(result, attempts)
            events.append(
                new_event("worker", "step_succeeded",
                          {"tool": step["tool"], "attempts": attempts})
            )
        except TransientError as exc:
            result_dict = {
                "tool": step["tool"], "status": "error",
                "output": None, "error": str(exc),
                "attempts": retry_policy.max_attempts,
            }
            events.append(
                new_event("worker", "step_failed",
                          {"tool": step["tool"], "error": str(exc)})
            )
        return {
            "results": list(state.get("results", [])) + [result_dict],
            "step_index": state["step_index"] + 1,
            "events": events,
        }

    def approval_gate_node(state: RunState) -> dict:
        step = state["plan"][state["step_index"]]
        events = list(state.get("events", []))
        events.append(
            new_event("approval_gate", "approval_requested", {"tool": step["tool"]})
        )
        decision = interrupt(
            {
                "action": "approval_required",
                "step": step,
                "reason": f"Tool {step['tool']!r} is high-risk and needs a human to approve it.",
            }
        )
        approved = bool(decision.get("approved", False))
        reviewer = decision.get("reviewer", "unknown")
        if approved:
            try:
                result, attempts = call_with_retry(
                    lambda: tool_server.call(step["tool"], step["args"]), retry_policy
                )
                result_dict = _result_dict(result, attempts)
            except TransientError as exc:
                result_dict = {
                    "tool": step["tool"], "status": "error",
                    "output": None, "error": str(exc),
                    "attempts": retry_policy.max_attempts,
                }
            events.append(
                new_event("approval_gate", "approved",
                          {"tool": step["tool"], "reviewer": reviewer})
            )
        else:
            result_dict = {
                "tool": step["tool"], "status": "skipped",
                "output": None, "error": "approval denied",
                "attempts": 0,
            }
            events.append(
                new_event("approval_gate", "denied",
                          {"tool": step["tool"], "reviewer": reviewer})
            )
        return {
            "results": list(state.get("results", [])) + [result_dict],
            "step_index": state["step_index"] + 1,
            "events": events,
        }

    def finalize_node(state: RunState) -> dict:
        results = state.get("results", [])
        succeeded = sum(1 for r in results if r["status"] == "ok")
        events = list(state.get("events", []))
        events.append(
            new_event("finalize", "run_finished",
                      {"steps": len(results), "succeeded": succeeded})
        )
        return {"status": "done", "events": events}

    def route_next(state: RunState) -> Literal["worker", "approval_gate", "finalize"]:
        if state.get("step_index", 0) >= len(state.get("plan", [])):
            return "finalize"
        next_step = state["plan"][state["step_index"]]
        if next_step.get("risk") == "high":
            return "approval_gate"
        return "worker"

    graph = StateGraph(RunState)
    graph.add_node("planner", plan_node)
    graph.add_node("worker", work_node)
    graph.add_node("approval_gate", approval_gate_node)
    graph.add_node("finalize", finalize_node)
    graph.add_edge(START, "planner")
    graph.add_conditional_edges("planner", route_next)
    graph.add_conditional_edges("worker", route_next)
    graph.add_conditional_edges("approval_gate", route_next)
    graph.add_edge("finalize", END)
    return graph
