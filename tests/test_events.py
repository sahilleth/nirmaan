"""Tests for event log and replay."""

from __future__ import annotations

from pathlib import Path

from nirmaan.events import EventLog, format_event_line, replay_events


def test_event_log_append_and_read(tmp_path: Path):
    log = EventLog(tmp_path, "sess-1")
    log.emit("turn_start", message="hello")
    log.emit("tool_call", name="read_file", arguments={"path": "x"})

    events = log.read_all()
    assert len(events) == 2
    assert events[0]["kind"] == "turn_start"
    assert events[0]["data"]["message"] == "hello"
    assert events[1]["kind"] == "tool_call"
    assert log.path.is_file()


def test_format_event_line_truncates():
    line = format_event_line(
        {
            "ts": "2025-01-01T00:00:00+00:00",
            "kind": "tool_result",
            "data": {"preview": "x" * 200},
        }
    )
    assert "[tool_result]" in line
    assert line.endswith("…")


def test_replay_events_prints(capsys):
    events = [
        {"ts": "t1", "kind": "turn_start", "data": {"message": "hi"}},
        {"ts": "t2", "kind": "turn_end", "data": {"result": "done"}},
    ]
    replay_events(events)
    out = capsys.readouterr().out
    assert "Replay (2 event(s))" in out
    assert "turn_start" in out
