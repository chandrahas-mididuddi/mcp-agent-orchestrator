"""Deterministic planner: turn a goal into an ordered list of tool steps.

The planner is rule-based (keyword matching on the goal) so runs are
fully reproducible offline. Each step names a tool, its arguments, and
its risk level; the graph uses the risk level to decide whether the
step needs a human approval gate.
"""

from __future__ import annotations


def plan_goal(goal: str) -> list[dict]:
    """Build a step list for ``goal``."""
    text = goal.lower()
    if "report" in text:
        return [
            {"tool": "search_knowledge_base", "args": {"query": goal}, "risk": "low"},
            {"tool": "fetch_record", "args": {"record_id": "REC-001"}, "risk": "low"},
            {"tool": "summarize_text", "args": {"text": goal}, "risk": "low"},
            {
                "tool": "write_report",
                "args": {"title": goal, "content": f"Report for goal: {goal}"},
                "risk": "high",
            },
        ]
    if "notify" in text or "alert" in text:
        return [
            {"tool": "fetch_record", "args": {"record_id": "REC-002"}, "risk": "low"},
            {
                "tool": "send_notification",
                "args": {"channel": "team", "message": goal},
                "risk": "medium",
            },
        ]
    if "flaky" in text:
        return [
            {"tool": "flaky_lookup", "args": {"query": goal}, "risk": "low"},
        ]
    return [
        {"tool": "search_knowledge_base", "args": {"query": goal}, "risk": "low"},
        {"tool": "summarize_text", "args": {"text": goal}, "risk": "low"},
    ]
