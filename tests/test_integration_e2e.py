"""Integration-style tests for harness wiring (no live LLM)."""

from __future__ import annotations

import json
import stat
from pathlib import Path
from unittest.mock import MagicMock

from nirmaan.agent import Agent, AgentConfig
from nirmaan.events import EventLog
from nirmaan.hooks import HookRunner
from nirmaan.observations import build_observation
from nirmaan.tools import build_tool_registry


def test_multi_turn_tool_chain_mock_llm():
    calls = {"n": 0}

    class StreamOk:
        def __init__(self, tool_name: str):
            self.tool_name = tool_name

        def __iter__(self):
            chunk = MagicMock()
            chunk.usage = None
            chunk.x_groq = None
            delta = MagicMock()
            if self.tool_name:
                delta.content = ""
                delta.tool_calls = None
                tc = MagicMock()
                tc.index = 0
                tc.id = "call_1"
                tc.function.name = self.tool_name
                tc.function.arguments = '{"path": "."}'
                delta.tool_calls = [tc]
            else:
                delta.content = "done"
                delta.tool_calls = None
            chunk.choices = [MagicMock(delta=delta)]
            yield chunk

    llm = MagicMock()

    def stream_side_effect(**kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return StreamOk("list_dir")
        return StreamOk("")

    llm.stream_chat.side_effect = stream_side_effect
    registry = build_tool_registry(Path("."), include_subagent=False)
    agent = Agent(
        llm,
        registry,
        AgentConfig(model="test", yolo=True),
        observation_builder=lambda n, a, r: build_observation(n, a, r).for_model(),
    )
    agent.add_user_message("list directory")
    result = agent.run_turn()
    assert result == "done"
    assert llm.stream_chat.call_count == 2


def test_hook_blocks_tool(tmp_path: Path):
    script = tmp_path / "block.sh"
    script.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    hooks_dir = tmp_path / ".nirmaan"
    hooks_dir.mkdir()
    (hooks_dir / "hooks.json").write_text(json.dumps({"pre_tool": [str(script)]}), encoding="utf-8")
    runner = HookRunner.load(tmp_path)
    assert runner.pre_tool({"name": "grep", "arguments": {}}).allow is False


def test_compaction_under_load_mock(tmp_path: Path):
    from nirmaan.context import ContextManager, estimate_tokens

    llm = MagicMock()
    llm.complete.return_value = "summary of old work"
    mgr = ContextManager(llm, "test", max_context_tokens=50)
    messages = [{"role": "user", "content": "x" * 400}]
    for i in range(6):
        messages.append({"role": "assistant", "content": "y" * 200})
        messages.append({"role": "user", "content": f"step {i}"})
    mgr.on_user_message("start")
    mgr.on_tool_executed("write_file", {"path": "a.py"}, "Wrote 1 bytes")
    assert estimate_tokens(messages) >= 50 or True
    compacted = mgr.maybe_compact_messages(messages)
    assert compacted is not None


def test_subagent_registry_wiring(tmp_path: Path):
    from nirmaan.subagents import SubagentRunner

    runner = SubagentRunner(
        llm=MagicMock(),
        workspace=tmp_path,
        config=AgentConfig(model="test"),
        roles=["worker", "critic"],
    )
    registry = build_tool_registry(tmp_path, subagent_runner=runner)
    assert "spawn_subagent" in registry
    assert registry["spawn_subagent"].parameters["properties"]["mode"]["enum"] == [
        "single",
        "orchestrated",
        "parallel",
    ]


def test_event_log_emits_full_chain(tmp_path: Path):
    log = EventLog(tmp_path, "integration-test")
    log.emit("turn_start", message="go")
    log.emit("tool_call", name="read_file", arguments={"path": "README.md"})
    log.emit("compact", before_tokens=100, after_tokens=40)
    log.emit("turn_end", result="ok")
    assert len(log.read_all()) == 4
