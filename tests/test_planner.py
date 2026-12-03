"""Planner tests: goals map to the right steps and risk levels."""

from mcp_orchestrator.planner import plan_goal


def test_report_goal_includes_high_risk_write_step():
    plan = plan_goal("Write a report on the top support themes this quarter.")
    tools = [s["tool"] for s in plan]
    assert tools == [
        "search_knowledge_base", "fetch_record", "summarize_text", "write_report",
    ]
    assert plan[-1]["risk"] == "high"


def test_notify_goal_uses_notification_step():
    plan = plan_goal("Notify the team about the export job status.")
    tools = [s["tool"] for s in plan]
    assert tools == ["fetch_record", "send_notification"]
    assert plan[-1]["risk"] == "medium"


def test_default_goal_is_read_only():
    plan = plan_goal("Research the top support themes.")
    assert [s["tool"] for s in plan] == ["search_knowledge_base", "summarize_text"]
    assert all(s["risk"] == "low" for s in plan)


def test_flaky_goal_exercises_retry_tool():
    plan = plan_goal("Run a flaky lookup for the export runbook.")
    assert plan == [
        {"tool": "flaky_lookup", "args": {"query": "Run a flaky lookup for the export runbook."}, "risk": "low"}
    ]
