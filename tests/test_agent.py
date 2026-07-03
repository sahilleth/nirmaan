"""Tests for agent loop helpers."""

from __future__ import annotations

import io
import sys
from unittest.mock import MagicMock

import httpx
import pytest
from groq import APIError

from nirmaan.agent import Agent, AgentConfig, AgentTurnError
from nirmaan.llm import extract_api_error_details, is_tool_use_failed
from nirmaan.tools import build_tool_registry


def _tool_use_error(failed_generation: str = "bad") -> APIError:
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    body = {
        "message": "Failed to call a function.",
        "type": "invalid_request_error",
        "code": "tool_use_failed",
        "failed_generation": failed_generation,
    }
    return APIError(body["message"], req, body=body)


def test_is_tool_use_failed():
    assert is_tool_use_failed(_tool_use_error())
    assert not is_tool_use_failed(ValueError("nope"))


def test_extract_api_error_details_flat_body():
    exc = _tool_use_error("<function=x>")
    details = extract_api_error_details(exc)
    assert details["failed_generation"] == "<function=x>"


def test_stream_retries_on_tool_use_failed():
    calls = {"n": 0}

    class FailThenOk:
        def __iter__(self):
            calls["n"] += 1
            if calls["n"] == 1:
                raise _tool_use_error()
            chunk = MagicMock()
            chunk.usage = None
            chunk.x_groq = None
            delta = MagicMock()
            delta.content = "done"
            delta.tool_calls = None
            chunk.choices = [MagicMock(delta=delta)]
            yield chunk

    llm = MagicMock()
    llm.stream_chat.side_effect = lambda **kw: FailThenOk()

    agent = Agent(
        llm,
        build_tool_registry(__import__("pathlib").Path(".")),
        AgentConfig(model="test", temperature=0.3, max_tool_use_retries=3),
    )
    agent.add_user_message("hi")
    sys.stdout = io.StringIO()
    try:
        result = agent.run_turn()
    finally:
        sys.stdout = sys.__stdout__
    assert result == "done"
    assert llm.stream_chat.call_count == 2


def test_api_error_rolls_back_messages_and_raises():
    class FailStream:
        def __iter__(self):
            raise _tool_use_error()

    llm = MagicMock()
    llm.stream_chat.return_value = FailStream()
    agent = Agent(
        llm,
        build_tool_registry(__import__("pathlib").Path(".")),
        AgentConfig(model="test", max_tool_use_retries=1),
    )
    agent.add_user_message("hi")
    with pytest.raises(AgentTurnError):
        agent.run_turn()
    assert len(agent.state.messages) == 1
