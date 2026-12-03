"""API tests: runs, approval flow, trace."""

import pytest
from fastapi.testclient import TestClient

from mcp_orchestrator.api import create_app


@pytest.fixture()
def client(tmp_path):
    from mcp_orchestrator.orchestrator import Orchestrator

    app = create_app(Orchestrator(trace_dir=tmp_path / "traces"))
    return TestClient(app)


def test_health_lists_tools(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert "write_report" in response.json()["tools"]


def test_low_risk_run_via_api(client):
    response = client.post(
        "/v1/runs", json={"goal": "Research the top support themes."}
    )
    assert response.status_code == 200
    assert response.json()["status"] == "done"
    assert len(response.json()["results"]) == 2


def test_report_run_pauses_then_approves_via_api(client):
    started = client.post(
        "/v1/runs",
        json={"goal": "Write a report on the top support themes this quarter."},
    ).json()
    assert started["status"] == "awaiting_approval"
    run_id = started["run_id"]

    approved = client.post(
        f"/v1/runs/{run_id}/approve",
        json={"approved": True, "reviewer": "lead.demo"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "done"

    trace = client.get(f"/v1/runs/{run_id}/trace").json()
    kinds = [e["event"] for e in trace["events"]]
    assert "approval_requested" in kinds
    assert "approved" in kinds
    assert "run_finished" in kinds


def test_approve_when_not_waiting_is_conflict(client):
    started = client.post(
        "/v1/runs", json={"goal": "Research the top support themes."}
    ).json()
    response = client.post(
        f"/v1/runs/{started['run_id']}/approve", json={"approved": True}
    )
    assert response.status_code == 409


def test_unknown_run_404s(client):
    assert client.get("/v1/runs/nope").status_code == 404
    assert client.get("/v1/runs/nope/trace").status_code == 404
