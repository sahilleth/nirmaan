"""Tests for session policy hints."""

from __future__ import annotations

from nirmaan.policy import analyze_events


def test_policy_suggest_compact_after_many_turns():
    events = [{"kind": "turn_start", "data": {}} for _ in range(8)]
    hints = analyze_events(events)
    assert hints.suggest_compact is True


def test_policy_suggest_caution_on_tool_errors():
    events = [
        {"kind": "tool_call", "data": {}},
        {"kind": "tool_result", "data": {"preview": "Error: fail"}},
        {"kind": "tool_call", "data": {}},
        {"kind": "tool_result", "data": {"preview": "Error: fail"}},
    ]
    hints = analyze_events(events)
    assert hints.suggest_approve_caution is True
