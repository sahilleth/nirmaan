"""Tests for replay re-execution."""

from __future__ import annotations

from pathlib import Path

from nirmaan.replay import extract_tool_calls, rerun_tool_calls
from nirmaan.tools import build_tool_registry


def test_rerun_tool_calls_dry_run():
    events = [
        {"kind": "tool_call", "data": {"name": "list_dir", "arguments": {"path": "."}}},
    ]
    registry = build_tool_registry(Path("."), include_subagent=False)
    result = rerun_tool_calls(events, registry, dry_run=True)
    assert result.tool_calls_replayed == 1
    assert result.results[0]["dry_run"] is True


def test_extract_tool_calls():
    events = [
        {"kind": "turn_start", "data": {}},
        {"kind": "tool_call", "data": {"name": "grep", "arguments": {"pattern": "x", "path": "."}}},
    ]
    calls = extract_tool_calls(events)
    assert len(calls) == 1
    assert calls[0]["name"] == "grep"
