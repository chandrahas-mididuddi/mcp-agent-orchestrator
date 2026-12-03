"""MCP-style tool servers.

A tool server is a registry of named tools with a JSON input schema,
a risk level, and a handler. Calls go through one entry point that
returns a uniform envelope, mirroring the MCP request/response shape
without needing a real MCP transport for this demo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Literal

Risk = Literal["low", "medium", "high"]


class ToolError(Exception):
    """Permanent tool failure — retrying will not help."""


class TransientError(Exception):
    """Temporary failure (timeout, 5xx) — safe to retry."""


@dataclass
class ToolDefinition:
    name: str
    description: str
    risk: Risk
    handler: Callable[[dict], Any]
    input_schema: dict = field(default_factory=dict)


@dataclass
class ToolCallResult:
    tool: str
    status: Literal["ok", "error", "skipped"]
    output: Any = None
    error: str | None = None


class ToolServer:
    """In-process registry of tools, with a call log for tracing."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}
        self.call_log: list[dict] = []
        self.notifications: list[dict] = []
        self.reports: dict[str, str] = {}
        self._flaky_failures_left = 0

    def register(self, definition: ToolDefinition) -> None:
        self._tools[definition.name] = definition

    def list_tools(self) -> list[dict]:
        return [
            {
                "name": t.name,
                "description": t.description,
                "risk": t.risk,
                "input_schema": t.input_schema,
            }
            for t in self._tools.values()
        ]

    def risk_of(self, name: str) -> Risk:
        tool = self._tools.get(name)
        if tool is None:
            raise ToolError(f"Unknown tool {name!r}")
        return tool.risk

    def call(self, name: str, args: dict | None = None) -> ToolCallResult:
        tool = self._tools.get(name)
        if tool is None:
            raise ToolError(f"Unknown tool {name!r}")
        args = dict(args or {})
        self.call_log.append({"tool": name, "args": args})
        try:
            output = tool.handler(args)
        except (TransientError, ToolError):
            raise
        except Exception as exc:  # noqa: BLE001 - surface as a tool error
            raise ToolError(f"{name} failed: {exc}") from exc
        return ToolCallResult(tool=name, status="ok", output=output)


# ---------------------------------------------------------------------------
# Built-in mock tools (deterministic, offline, synthetic data only).
# ---------------------------------------------------------------------------

_KNOWLEDGE_BASE = [
    {
        "id": "KB-001",
        "title": "Quarterly support themes",
        "text": "The top support themes this quarter are login failures after "
        "password resets and slow report exports.",
    },
    {
        "id": "KB-002",
        "title": "Report export runbook",
        "text": "Exports over 10,000 rows are paginated; the nightly job "
        "rebuilds the export cache at 02:00 UTC.",
    },
    {
        "id": "KB-003",
        "title": "On-call handover notes",
        "text": "Handover covers the fraud queue, the export job, and the "
        "Bedrock model endpoint health checks.",
    },
]

_RECORDS = {
    "REC-001": {
        "record_id": "REC-001",
        "type": "support_summary",
        "tickets": 42,
        "top_issue": "login failures after password resets",
    },
    "REC-002": {
        "record_id": "REC-002",
        "type": "export_job",
        "rows_exported": 128_400,
        "status": "healthy",
    },
}


def default_tool_server(flaky_failures: int = 2) -> ToolServer:
    """A tool server with the demo tool set registered."""
    server = ToolServer()
    server._flaky_failures_left = flaky_failures

    def search_knowledge_base(args: dict) -> dict:
        query = str(args.get("query", "")).lower()
        words = [w for w in query.split() if len(w) > 2]
        hits = [
            p for p in _KNOWLEDGE_BASE
            if any(w in (p["title"] + " " + p["text"]).lower() for w in words)
        ]
        return {"hits": hits or _KNOWLEDGE_BASE[:1], "count": len(hits) or 1}

    def fetch_record(args: dict) -> dict:
        record_id = str(args.get("record_id", ""))
        record = _RECORDS.get(record_id)
        if record is None:
            raise ToolError(f"Record {record_id!r} not found")
        return record

    def summarize_text(args: dict) -> dict:
        text = str(args.get("text", ""))
        first = text.split(".")[0].strip()
        return {"summary": first + "." if first else "", "word_count": len(text.split())}

    def send_notification(args: dict) -> dict:
        note = {"channel": args.get("channel", "team"), "message": args.get("message", "")}
        server.notifications.append(note)
        return {"sent": True, "channel": note["channel"]}

    def write_report(args: dict) -> dict:
        title = str(args.get("title", "untitled"))
        server.reports[title] = str(args.get("content", ""))
        return {"written": True, "title": title}

    def execute_action(args: dict) -> dict:
        return {"executed": args.get("action", ""), "target": args.get("target", "")}

    def flaky_lookup(args: dict) -> dict:
        if server._flaky_failures_left > 0:
            server._flaky_failures_left -= 1
            raise TransientError("flaky_lookup: upstream timeout (simulated)")
        return {"result": f"lookup ok for {args.get('query', '')}"}

    server.register(ToolDefinition(
        name="search_knowledge_base",
        description="Search the internal knowledge base for relevant passages.",
        risk="low", handler=search_knowledge_base,
        input_schema={"type": "object", "properties": {"query": {"type": "string"}}},
    ))
    server.register(ToolDefinition(
        name="fetch_record",
        description="Fetch a structured record by id.",
        risk="low", handler=fetch_record,
        input_schema={"type": "object", "properties": {"record_id": {"type": "string"}}},
    ))
    server.register(ToolDefinition(
        name="summarize_text",
        description="Summarize a short text to one sentence.",
        risk="low", handler=summarize_text,
        input_schema={"type": "object", "properties": {"text": {"type": "string"}}},
    ))
    server.register(ToolDefinition(
        name="send_notification",
        description="Send a message to a team channel.",
        risk="medium", handler=send_notification,
        input_schema={"type": "object", "properties": {
            "channel": {"type": "string"}, "message": {"type": "string"}}},
    ))
    server.register(ToolDefinition(
        name="write_report",
        description="Write a report document. Side effect: needs approval.",
        risk="high", handler=write_report,
        input_schema={"type": "object", "properties": {
            "title": {"type": "string"}, "content": {"type": "string"}}},
    ))
    server.register(ToolDefinition(
        name="execute_action",
        description="Execute an external action. Side effect: needs approval.",
        risk="high", handler=execute_action,
        input_schema={"type": "object", "properties": {
            "action": {"type": "string"}, "target": {"type": "string"}}},
    ))
    server.register(ToolDefinition(
        name="flaky_lookup",
        description="A lookup that fails transiently a few times, then succeeds.",
        risk="low", handler=flaky_lookup,
        input_schema={"type": "object", "properties": {"query": {"type": "string"}}},
    ))
    return server
