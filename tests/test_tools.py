"""Tool server tests: registry, built-ins, errors."""

import pytest

from mcp_orchestrator.tools import ToolError, TransientError, default_tool_server


def test_search_knowledge_base_returns_hits(tool_server):
    result = tool_server.call("search_knowledge_base", {"query": "report exports"})
    assert result.status == "ok"
    assert result.output["count"] >= 1
    assert "export" in result.output["hits"][0]["text"].lower()


def test_fetch_record_found_and_missing(tool_server):
    found = tool_server.call("fetch_record", {"record_id": "REC-001"})
    assert found.output["tickets"] == 42
    with pytest.raises(ToolError, match="not found"):
        tool_server.call("fetch_record", {"record_id": "REC-404"})


def test_unknown_tool_raises(tool_server):
    with pytest.raises(ToolError, match="Unknown tool"):
        tool_server.call("does_not_exist", {})


def test_send_notification_is_recorded(tool_server):
    result = tool_server.call(
        "send_notification", {"channel": "team", "message": "hello"}
    )
    assert result.output["sent"] is True
    assert tool_server.notifications == [{"channel": "team", "message": "hello"}]


def test_write_report_is_stored(tool_server):
    tool_server.call("write_report", {"title": "Q1", "content": "findings"})
    assert tool_server.reports["Q1"] == "findings"


def test_flaky_lookup_fails_then_succeeds(tool_server):
    with pytest.raises(TransientError):
        tool_server.call("flaky_lookup", {"query": "x"})
    with pytest.raises(TransientError):
        tool_server.call("flaky_lookup", {"query": "x"})
    ok = tool_server.call("flaky_lookup", {"query": "x"})
    assert ok.output["result"] == "lookup ok for x"


def test_list_tools_reports_risk_levels(tool_server):
    risks = {t["name"]: t["risk"] for t in tool_server.list_tools()}
    assert risks["search_knowledge_base"] == "low"
    assert risks["send_notification"] == "medium"
    assert risks["write_report"] == "high"
    assert risks["execute_action"] == "high"
