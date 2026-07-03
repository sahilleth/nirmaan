"""Optional live LLM integration tests."""

from __future__ import annotations

import os

import pytest

from nirmaan.agent import build_system_message, stream_delta_text
from nirmaan.llm import LLMClient, build_llm_config
from nirmaan.tools import get_openai_tool_schemas

pytestmark = pytest.mark.integration


@pytest.fixture
def llm_client():
    provider = os.environ.get("NIRMAAN_PROVIDER", "groq").strip().lower()
    try:
        config = build_llm_config(provider)
    except ValueError as exc:
        pytest.skip(str(exc))
    client = LLMClient(config)
    if provider in {"vllm", "ollama"}:
        try:
            client.check_connection()
        except ConnectionError as exc:
            pytest.skip(str(exc))
    return client


def test_live_streaming_completion(llm_client):
    stream = llm_client.stream_chat(
        model=llm_client.config.model,
        messages=[{"role": "user", "content": "Reply with exactly: pong"}],
        temperature=0,
    )
    text = ""
    last = None
    for chunk in stream:
        last = chunk
        if chunk.choices:
            text += stream_delta_text(chunk.choices[0].delta)
    assert text.strip(), (
        "expected streamed text in delta.content and/or delta.reasoning; "
        f"last chunk={last.model_dump() if last else None}"
    )
    assert last is not None


def test_live_tool_call_read_file(llm_client, workspace, registry):
    tools = get_openai_tool_schemas(registry)
    sample = workspace / "sample.txt"
    sample.write_text("integration test content", encoding="utf-8")
    response = llm_client._client.chat.completions.create(
        model=llm_client.config.model,
        messages=[
            build_system_message(),
            {
                "role": "user",
                "content": f"Use read_file to read {sample.name} and quote its content.",
            },
        ],
        tools=tools,
        tool_choice="auto",
        temperature=0,
        max_tokens=256,
    )
    msg = response.choices[0].message
    assert msg.tool_calls, "expected model to emit a tool call"
    assert msg.tool_calls[0].function.name == "read_file"
