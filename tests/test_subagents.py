"""Tests for subagent registry wiring."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from nirmaan.agent import AgentConfig
from nirmaan.subagents import SubagentRunner
from nirmaan.tools import build_tool_registry


def test_spawn_subagent_tool_registered(tmp_path: Path):
    runner = SubagentRunner(
        llm=MagicMock(),
        workspace=tmp_path,
        config=AgentConfig(model="test"),
    )
    registry = build_tool_registry(tmp_path, subagent_runner=runner)
    assert "spawn_subagent" in registry
    assert registry["spawn_subagent"].category == "dangerous"


def test_subagent_registry_excludes_spawn(tmp_path: Path):
    runner = SubagentRunner(
        llm=MagicMock(),
        workspace=tmp_path,
        config=AgentConfig(model="test"),
    )
    registry = build_tool_registry(tmp_path, include_subagent=False, subagent_runner=runner)
    assert "spawn_subagent" not in registry
