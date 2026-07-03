"""Tests for REPL slash commands."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from nirmaan.agent import Agent, AgentConfig
from nirmaan.context import ContextManager
from nirmaan.repl import handle_slash_command, is_slash_command
from nirmaan.session import create_session
from nirmaan.terminal import TerminalStyle
from nirmaan.tools import build_tool_registry


def test_is_slash_command():
    assert is_slash_command("/sessions")
    assert is_slash_command("  /help  ")
    assert not is_slash_command("sessions")
    assert not is_slash_command("read /sessions/foo")


def test_sessions_command_lists_without_agent(capsys):
    workspace = Path(".").resolve()
    session = create_session("test", workspace)
    agent = Agent(MagicMock(), build_tool_registry(workspace), AgentConfig(model="test"))
    context_mgr = ContextManager(MagicMock(), "test")
    printed: list[Path] = []

    handle_slash_command(
        "/sessions",
        agent=agent,
        context_mgr=context_mgr,
        session=session,
        workspace=workspace,
        style=TerminalStyle(color=False),
        print_sessions=lambda ws: printed.append(ws),
        save_session_state=lambda: None,
    )

    assert printed == [workspace]
    assert len(agent.state.messages) == 0
    captured = capsys.readouterr()
    assert "nirmaan>" not in captured.out
