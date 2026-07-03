"""One-command demo — mock session without API keys."""

from __future__ import annotations

import json
import time
from pathlib import Path

from nirmaan.events import EventLog, format_event_line

DEMO_SCRIPT: list[tuple[str, dict]] = [
    ("turn_start", {"message": "Summarize README.md"}),
    ("tool_call", {"name": "read_file", "arguments": {"path": "README.md"}}),
    ("tool_result", {"name": "read_file", "preview": "# Nirmaan…"}),
    ("compact", {"before_tokens": 12000, "after_tokens": 4200}),
    ("hook_block", {"phase": "pre_tool", "tool": "run_shell", "message": "demo hook"}),
    ("subagent_start", {"task": "grep for TODO", "tools": ["grep"]}),
    ("subagent_end", {"task": "grep for TODO", "result": "No matches"}),
    ("turn_end", {"result": "README describes a model-agnostic agent harness.", "tokens": 512}),
]


def run_demo(workspace: Path, *, session_id: str = "demo-session") -> Path:
    log = EventLog(workspace, session_id)
    if log.path.is_file():
        log.path.unlink()

    print("Nirmaan demo (mock mode — no LLM/API key required)\n")
    print("-" * 72)
    events: list[dict] = []
    for kind, data in DEMO_SCRIPT:
        event = log.emit(kind, **data)
        events.append(event)
        print(format_event_line(event))
        time.sleep(0.05)
    print("-" * 72)

    viewer_dir = workspace / "viewer"
    viewer_dir.mkdir(parents=True, exist_ok=True)
    trace_export = viewer_dir / "demo-trace.json"
    trace_export.write_text(
        json.dumps(events, indent=2, default=str),
        encoding="utf-8",
    )
    demo_js = viewer_dir / "demo-data.js"
    demo_js.write_text(
        "window.NIRMAAN_DEMO_TRACE = "
        + json.dumps(events, default=str)
        + ";\n",
        encoding="utf-8",
    )

    print(f"\nDemo events written to: {log.path}")
    print(f"Viewer trace file:      {trace_export}")
    print(f"Replay with: nirmaan replay {session_id}")
    print(f"Re-run tools: nirmaan replay {session_id} --rerun")
    print("Full demo (viewer opens automatically): ./demo")
    return log.path
