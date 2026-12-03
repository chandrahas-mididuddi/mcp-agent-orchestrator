"""Graph tests: end-to-end runs, approval gate, resume, retries."""

import pytest

from mcp_orchestrator.orchestrator import Orchestrator


def test_low_risk_goal_runs_to_done(orchestrator):
    snapshot = orchestrator.run("Research the top support themes and summarize them.")
    assert snapshot["status"] == "done"
    assert [r["tool"] for r in snapshot["results"]] == [
        "search_knowledge_base", "summarize_text",
    ]
    assert all(r["status"] == "ok" for r in snapshot["results"])
    assert snapshot["pending_step"] is None


def test_report_goal_pauses_for_approval(orchestrator):
    snapshot = orchestrator.run(
        "Write a report on the top support themes this quarter.", run_id="run-report"
    )
    assert snapshot["status"] == "awaiting_approval"
    assert snapshot["pending_step"]["tool"] == "write_report"
    # The three low-risk steps already ran.
    assert len(snapshot["results"]) == 3


def test_approve_resume_writes_report(orchestrator):
    orchestrator.run(
        "Write a report on the top support themes this quarter.", run_id="run-approve"
    )
    resumed = orchestrator.resume("run-approve", approved=True, reviewer="lead.demo")
    assert resumed["status"] == "done"
    assert resumed["results"][-1]["tool"] == "write_report"
    assert resumed["results"][-1]["status"] == "ok"
    assert "Write a report on the top support themes this quarter." in orchestrator.tool_server.reports


def test_deny_resume_skips_high_risk_step(orchestrator):
    orchestrator.run(
        "Write a report on the top support themes this quarter.", run_id="run-deny"
    )
    resumed = orchestrator.resume("run-deny", approved=False, reviewer="lead.demo")
    assert resumed["status"] == "done"
    last = resumed["results"][-1]
    assert last["tool"] == "write_report"
    assert last["status"] == "skipped"
    assert last["error"] == "approval denied"
    assert orchestrator.tool_server.reports == {}


def test_resume_when_not_waiting_raises(orchestrator):
    orchestrator.run("Research the top support themes.", run_id="run-simple")
    with pytest.raises(ValueError, match="not awaiting approval"):
        orchestrator.resume("run-simple", approved=True)


def test_flaky_goal_retries_to_success(tmp_path):
    orch = Orchestrator(trace_dir=tmp_path / "traces")
    # Speed the retry delays up for the test run.
    orch.retry_policy.base_delay_seconds = 0.01
    orch.retry_policy.max_delay_seconds = 0.05
    snapshot = orch.run("Run a flaky lookup for the export runbook.")
    assert snapshot["status"] == "done"
    assert snapshot["results"][0]["status"] == "ok"
    assert snapshot["results"][0]["attempts"] == 3


def test_trace_file_written(orchestrator, tmp_path):
    snapshot = orchestrator.run("Research the top support themes.", run_id="run-trace")
    trace_path = tmp_path / "traces" / "run-trace.jsonl"
    assert trace_path.exists()
    lines = trace_path.read_text().strip().splitlines()
    assert len(lines) == len(snapshot["events"])
    assert any("plan_created" in line for line in lines)
    assert any("run_finished" in line for line in lines)


def test_get_run_unknown_returns_none(orchestrator):
    assert orchestrator.get_run("no-such-run") is None
