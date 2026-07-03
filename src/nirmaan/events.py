"""Append-only event log and replay for sessions."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EVENTS_FILENAME = "events.jsonl"


def session_events_path(workspace: Path, session_id: str) -> Path:
    return workspace / ".nirmaan" / "sessions" / session_id / EVENTS_FILENAME


class EventLog:
    """Append-only JSONL event log per session."""

    def __init__(self, workspace: Path, session_id: str) -> None:
        self.workspace = workspace
        self.session_id = session_id
        self.path = session_events_path(workspace, session_id)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, kind: str, **data: Any) -> dict[str, Any]:
        event = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "session_id": self.session_id,
            "kind": kind,
            "data": data,
        }
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, default=str) + "\n")
        try:
            from nirmaan.telemetry import export_event

            export_event(event)
        except Exception:
            pass
        return event

    def read_all(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        events: list[dict[str, Any]] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return events


def format_event_line(event: dict[str, Any]) -> str:
    kind = event.get("kind", "?")
    ts = event.get("ts", "")
    data = event.get("data", {})
    preview = json.dumps(data, default=str)
    if len(preview) > 120:
        preview = preview[:120] + "…"
    return f"{ts}  [{kind}]  {preview}"


def replay_events(events: list[dict[str, Any]], *, limit: int | None = None) -> None:
    """Print a human-readable timeline of session events."""
    if not events:
        print("No events recorded for this session.")
        return
    subset = events[-limit:] if limit else events
    print(f"Replay ({len(subset)} event(s)):")
    print("-" * 72)
    for event in subset:
        print(format_event_line(event))
