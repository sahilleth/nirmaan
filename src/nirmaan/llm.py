"""Model-agnostic LLM client — Groq, OpenAI, vLLM, Ollama."""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal

from nirmaan.cache import supports_prompt_cache_key
from nirmaan.constants import (
    DEFAULT_BASE_URLS,
    DEFAULT_MODELS,
    PROVIDER_ENV_KEYS,
)

logger = logging.getLogger("nirmaan.llm")

ProviderName = Literal["groq", "openai", "vllm", "ollama"]
SUPPORTED_PROVIDERS: tuple[ProviderName, ...] = ("groq", "openai", "vllm", "ollama")


@dataclass(frozen=True)
class LLMConfig:
    provider: ProviderName
    model: str
    api_key: str | None = None
    base_url: str | None = None


def default_model(provider: ProviderName) -> str:
    return DEFAULT_MODELS[provider]


def resolve_provider(raw: str) -> ProviderName:
    name = raw.strip().lower()
    if name not in SUPPORTED_PROVIDERS:
        raise ValueError(
            f"Unknown provider {raw!r}. Choose from: {', '.join(SUPPORTED_PROVIDERS)}"
        )
    return name  # type: ignore[return-value]


def resolve_model(provider: ProviderName, model: str | None) -> str:
    if model:
        return model
    return default_model(provider)


def _env_api_key(provider: ProviderName) -> str | None:
    for key in PROVIDER_ENV_KEYS.get(provider, ()):
        value = os.environ.get(key, "").strip()
        if value:
            return value
    return None


def _env_base_url(provider: ProviderName) -> str | None:
    if provider == "vllm":
        return os.environ.get("VLLM_BASE_URL", "").strip() or None
    if provider == "ollama":
        return os.environ.get("OLLAMA_BASE_URL", "").strip() or None
    if provider == "openai":
        return os.environ.get("OPENAI_BASE_URL", "").strip() or None
    return os.environ.get("NIRMAAN_BASE_URL", "").strip() or None


def build_llm_config(
    provider: str,
    *,
    model: str | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
) -> LLMConfig:
    resolved = resolve_provider(provider)
    resolved_model = resolve_model(resolved, model)
    resolved_key = api_key or _env_api_key(resolved)
    resolved_base = base_url or _env_base_url(resolved) or DEFAULT_BASE_URLS.get(resolved)

    if resolved == "groq" and not resolved_key:
        raise ValueError(
            "GROQ_API_KEY is not set. Export it or add to .env / .nirmaan/.env."
        )
    if resolved == "openai" and not resolved_key:
        raise ValueError(
            "OPENAI_API_KEY is not set. Export it or add to .env / .nirmaan/.env."
        )
    if resolved in {"vllm", "ollama"} and not resolved_base:
        raise ValueError(
            f"{resolved} requires --base-url or "
            f"{('VLLM' if resolved == 'vllm' else 'OLLAMA')}_BASE_URL."
        )

    return LLMConfig(
        provider=resolved,
        model=resolved_model,
        api_key=resolved_key,
        base_url=resolved_base,
    )


class LLMClient:
    """Thin wrapper over Groq or OpenAI-compatible chat completion APIs."""

    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        self._client = self._build_client(config)

    @staticmethod
    def _build_client(config: LLMConfig) -> Any:
        if config.provider == "groq":
            from groq import Groq

            return Groq(api_key=config.api_key)
        from openai import OpenAI

        key = config.api_key or "EMPTY"
        return OpenAI(api_key=key, base_url=config.base_url)

    def check_connection(self) -> None:
        """Fail fast when the backend is unreachable (OpenAI-compatible providers)."""
        if self.config.provider == "groq":
            return
        try:
            self._client.models.list()
        except Exception as exc:
            raise ConnectionError(
                f"Cannot reach {self.config.provider} at {self.config.base_url}: {exc}"
            ) from exc

    def stream_chat(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float,
        prompt_cache_key: str | None = None,
    ) -> Iterator[Any]:
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "temperature": temperature,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        if self.config.provider in {"openai", "vllm"}:
            kwargs["stream_options"] = {"include_usage": True}
        if prompt_cache_key and supports_prompt_cache_key(self.config.provider):
            kwargs["prompt_cache_key"] = prompt_cache_key
        return self._client.chat.completions.create(**kwargs)

    def complete(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float,
    ) -> str:
        response = self._client.chat.completions.create(
            model=model,
            messages=messages,
            stream=False,
            temperature=temperature,
        )
        msg = response.choices[0].message
        return message_text(msg)


def message_text(message: Any) -> str:
    parts: list[str] = []
    if isinstance(message.content, str) and message.content:
        parts.append(message.content)
    for attr in ("reasoning", "reasoning_content"):
        value = getattr(message, attr, None)
        if isinstance(value, str) and value:
            parts.append(value)
    return "".join(parts)


def usage_from_chunk(chunk: Any) -> Any | None:
    if getattr(chunk, "usage", None):
        return chunk.usage
    x_groq = getattr(chunk, "x_groq", None)
    if x_groq and getattr(x_groq, "usage", None):
        return x_groq.usage
    return None


def _error_body(exc: BaseException) -> dict[str, Any] | None:
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        return body
    return None


def _error_message(exc: BaseException) -> str:
    message = getattr(exc, "message", None)
    if isinstance(message, str) and message:
        return message
    return str(exc)


def extract_api_error_details(exc: BaseException) -> dict[str, Any]:
    details: dict[str, Any] = {
        "type": type(exc).__name__,
        "message": _error_message(exc),
        "failed_generation": None,
        "body": _error_body(exc),
    }
    body = details["body"]
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            error_obj = err
        elif any(k in body for k in ("message", "failed_generation", "code")):
            error_obj = body
        else:
            error_obj = {}
        fg = error_obj.get("failed_generation")
        if isinstance(fg, dict):
            details["failed_generation"] = json.dumps(fg, indent=2)
        elif fg:
            details["failed_generation"] = str(fg)
        nested_message = error_obj.get("message")
        if nested_message:
            details["message"] = str(nested_message)
    return details


def is_retriable_api_error(exc: BaseException) -> bool:
    name = type(exc).__name__
    if name in {"APIError", "APIConnectionError", "APIResponseValidationError", "RateLimitError"}:
        return True
    module = type(exc).__module__ or ""
    if "openai" in module and name.endswith("Error"):
        return True
    if "groq" in module and name.endswith("Error"):
        return True
    return False


def is_tool_use_failed(exc: BaseException) -> bool:
    message = _error_message(exc).lower()
    if "failed to call a function" in message:
        return True
    if "tool_use_failed" in message:
        return True
    body = _error_body(exc)
    if not isinstance(body, dict):
        return False
    err = body.get("error")
    if not isinstance(err, dict):
        err = body
    if err.get("code") == "tool_use_failed":
        return True
    return bool(err.get("failed_generation"))
