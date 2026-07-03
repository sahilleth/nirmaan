"""Tests for one-command demo."""

from __future__ import annotations

import json
from pathlib import Path

from nirmaan.demo import run_demo


def test_run_demo_writes_trace_files(workspace: Path):
    events_path = run_demo(workspace)
    assert events_path.is_file()
    assert events_path.name == "events.jsonl"

    viewer_trace = workspace / "viewer" / "demo-trace.json"
    assert viewer_trace.is_file()
    events = json.loads(viewer_trace.read_text(encoding="utf-8"))
    assert isinstance(events, list)
    assert len(events) == 8
    assert events[0]["kind"] == "turn_start"

    demo_js = workspace / "viewer" / "demo-data.js"
    assert demo_js.is_file()
    assert "NIRMAAN_DEMO_TRACE" in demo_js.read_text(encoding="utf-8")

    run_demo(workspace)
    events = json.loads(viewer_trace.read_text(encoding="utf-8"))
    assert len(events) == 8
