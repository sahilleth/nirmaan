"""Tests for model-agnostic LLM client."""

from __future__ import annotations

import pytest

from nirmaan.llm import (
    build_llm_config,
    extract_api_error_details,
    is_tool_use_failed,
    resolve_provider,
)


def test_resolve_provider():
    assert resolve_provider("groq") == "groq"
    assert resolve_provider("VLLM") == "vllm"
    with pytest.raises(ValueError, match="Unknown provider"):
        resolve_provider("unknown")


def test_build_llm_config_groq_requires_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("NIRMAAN_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        build_llm_config("groq")


def test_build_llm_config_groq(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    cfg = build_llm_config("groq", model="openai/gpt-oss-120b")
    assert cfg.provider == "groq"
    assert cfg.model == "openai/gpt-oss-120b"
    assert cfg.api_key == "test-key"


def test_build_llm_config_vllm_defaults(monkeypatch):
    monkeypatch.delenv("VLLM_BASE_URL", raising=False)
    cfg = build_llm_config("vllm")
    assert cfg.provider == "vllm"
    assert cfg.base_url == "http://localhost:8000/v1"
    assert "Qwen" in cfg.model


def test_build_llm_config_ollama_custom_base(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1")
    cfg = build_llm_config("ollama", model="codellama")
    assert cfg.base_url == "http://127.0.0.1:11434/v1"
    assert cfg.model == "codellama"


def test_is_tool_use_failed_from_message():
    exc = Exception("Failed to call a function.")
    assert is_tool_use_failed(exc)


def test_extract_api_error_details():
    class FakeAPIError(Exception):
        message = "bad request"
        body = {"code": "tool_use_failed", "failed_generation": "x"}

    exc = FakeAPIError("bad request")
    details = extract_api_error_details(exc)
    assert details["failed_generation"] == "x"
