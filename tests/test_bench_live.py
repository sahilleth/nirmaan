"""Tests for live benchmark harness."""

from __future__ import annotations

import argparse
from pathlib import Path
from unittest.mock import MagicMock

from nirmaan.bench_live import list_live_suites, run_suite_live
from nirmaan.bench_tasks import LIVE_SUITES


class _StreamChunk:
    def __init__(self, tool_name: str | None, arguments: str = "{}"):
        self.tool_name = tool_name
        self.arguments = arguments

    def __iter__(self):
        chunk = MagicMock()
        chunk.usage = MagicMock(prompt_tokens=10, completion_tokens=5, total_tokens=15)
        chunk.x_groq = None
        delta = MagicMock()
        if self.tool_name:
            delta.content = ""
            tc = MagicMock()
            tc.index = 0
            tc.id = "call_1"
            tc.function.name = self.tool_name
            tc.function.arguments = self.arguments
            delta.tool_calls = [tc]
        else:
            delta.content = "fixed"
            delta.tool_calls = None
        chunk.choices = [MagicMock(delta=delta)]
        yield chunk


def _mock_llm_for_humaneval():
    calls = {"n": 0}
    llm = MagicMock()
    llm.config = MagicMock(model="test-model", provider="groq")

    def stream_side_effect(**kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return _StreamChunk(
                "edit_file",
                '{"path":"calc.py","old_string":"return a - b","new_string":"return a + b"}',
            )
        if calls["n"] == 2:
            return _StreamChunk("run_shell", '{"command":"pytest -q verify_test.py"}')
        return _StreamChunk(None)

    llm.stream_chat.side_effect = stream_side_effect
    return llm


def test_list_live_suites():
    names = list_live_suites()
    assert "humaneval-mini" in names
    assert len(LIVE_SUITES["humaneval-mini"]) == 5
    assert len(LIVE_SUITES["swe-lite-mini"]) == 5


def test_live_suite_has_verify_commands():
    task = LIVE_SUITES["humaneval-mini"][0]
    assert task.verify_command
    assert "calc.py" in task.workspace_files


def test_run_suite_live_mock_humaneval(workspace: Path):
    args = argparse.Namespace(
        config=None,
        provider="groq",
        model="test",
        api_key="test",
        base_url=None,
        verbose=False,
        debug=False,
        temperature=0.2,
    )
    report = run_suite_live(
        workspace,
        "humaneval-mini",
        args,
        mock_llm=_mock_llm_for_humaneval(),
    )
    assert len(report.results) == 5
    assert report.results[0].task_id == "add-two-numbers"
    assert report.results[0].success is True
