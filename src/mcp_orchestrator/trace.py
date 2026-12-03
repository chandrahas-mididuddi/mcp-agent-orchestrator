"""JSONL trace logging for orchestrator runs."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def new_event(node: str, event: str, detail: dict | None = None) -> dict:
    return {
        "ts": datetime.now(timezone.utc).isoformat(),
        "node": node,
        "event": event,
        "detail": detail or {},
    }


class TraceLogger:
    """Appends trace events to a JSONL file and keeps them in memory."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else None
        self.events: list[dict] = []
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, event: dict) -> None:
        self.events.append(event)
        if self.path is not None:
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(event) + "\n")
