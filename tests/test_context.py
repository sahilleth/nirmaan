"""Tests for context / compaction helpers."""

from __future__ import annotations

from unittest.mock import MagicMock

from nirmaan.constants import TOOL_CALLS_PER_BOUNDARY
from nirmaan.context import (
    CompactionState,
    ContextManager,
    estimate_tokens,
    is_subgoal_boundary,
    track_tool_execution,
)


def test_estimate_tokens_empty_returns_one():
    assert estimate_tokens([]) == 1


def test_estimate_tokens_from_content():
    msgs = [{"role": "user", "content": "x" * 400}]
    assert estimate_tokens(msgs) == 100


def test_subgoal_boundaries():
    assert is_subgoal_boundary("write_file", "Wrote 10 bytes")
    assert is_subgoal_boundary("run_shell", "exit_code=0\nstdout:\nok")
    assert not is_subgoal_boundary("read_file", "file contents")
    assert not is_subgoal_boundary("write_file", "Error executing write_file")


def test_track_tool_execution_records_files():
    state = CompactionState()
    track_tool_execution(state, "read_file", {"path": "a.py"}, "content")
    track_tool_execution(state, "write_file", {"path": "b.py"}, "Wrote 1 bytes")
    track_tool_execution(state, "edit_file", {"path": "c.py"}, "Edited")
    track_tool_execution(state, "run_shell", {"command": "pytest"}, "exit_code=0")
    track_tool_execution(state, "read_file", {"path": "missing.py"}, "Error: not found")

    assert state.files_read == {"a.py"}
    assert state.files_written == {"b.py"}
    assert state.files_edited == {"c.py"}
    assert state.commands_run == ["pytest"]
    assert "missing.py" not in state.files_read


def test_compaction_state_roundtrip():
    state = CompactionState(
        original_user_request="build feature",
        compacted=True,
        compaction_count=2,
        files_read={"x.py"},
    )
    restored = CompactionState.from_dict(state.to_dict())
    assert restored.original_user_request == "build feature"
    assert restored.compaction_count == 2
    assert restored.files_read == {"x.py"}


def test_tool_calls_per_boundary_triggers_pending():
    mgr = ContextManager(MagicMock(), "test", max_context_tokens=10)
    for i in range(TOOL_CALLS_PER_BOUNDARY):
        mgr.on_tool_executed("grep", {"pattern": "x", "path": "."}, f"match {i}")
    assert mgr._pending_boundary is True
