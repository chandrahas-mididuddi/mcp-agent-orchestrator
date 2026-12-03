import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mcp_orchestrator.orchestrator import Orchestrator  # noqa: E402
from mcp_orchestrator.retry import RetryPolicy  # noqa: E402
from mcp_orchestrator.tools import default_tool_server  # noqa: E402


@pytest.fixture()
def tool_server():
    return default_tool_server(flaky_failures=2)


@pytest.fixture()
def fast_retry():
    return RetryPolicy(
        max_attempts=3, base_delay_seconds=0.01, backoff_factor=2.0,
        max_delay_seconds=0.05, jitter=False,
    )


@pytest.fixture()
def orchestrator(tmp_path):
    return Orchestrator(trace_dir=tmp_path / "traces")
