"""Prompt / KV cache helpers — stable prefixes, API keys, usage metrics."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any


@dataclass
class CacheStats:
    prompt_tokens: int = 0
    cached_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    @property
    def cache_hit_rate(self) -> float:
        if self.prompt_tokens <= 0:
            return 0.0
        return min(1.0, self.cached_tokens / self.prompt_tokens)

    def to_dict(self) -> dict[str, Any]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "cached_tokens": self.cached_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "cache_hit_rate": round(self.cache_hit_rate, 4),
        }


def extract_cache_stats(usage: Any) -> CacheStats:
    """Parse provider usage objects for prompt-cache / KV reuse metrics."""
    if usage is None:
        return CacheStats()

    if isinstance(usage, dict):
        prompt = int(usage.get("prompt_tokens", 0) or 0)
        completion = int(usage.get("completion_tokens", 0) or 0)
        total = int(usage.get("total_tokens", 0) or prompt + completion)
        cached = int(usage.get("cached_tokens", 0) or 0)
        details = usage.get("prompt_tokens_details")
        if isinstance(details, dict) and not cached:
            cached = int(details.get("cached_tokens", 0) or 0)
        return CacheStats(
            prompt_tokens=prompt,
            cached_tokens=cached,
            completion_tokens=completion,
            total_tokens=total,
        )

    prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion = int(getattr(usage, "completion_tokens", 0) or 0)
    total = int(getattr(usage, "total_tokens", 0) or prompt + completion)
    cached = int(getattr(usage, "cached_tokens", 0) or 0)
    details = getattr(usage, "prompt_tokens_details", None)
    if details is not None:
        cached = int(getattr(details, "cached_tokens", cached) or cached)
    return CacheStats(
        prompt_tokens=prompt,
        cached_tokens=cached,
        completion_tokens=completion,
        total_tokens=total,
    )


def merge_cache_stats(base: CacheStats, other: CacheStats) -> CacheStats:
    return CacheStats(
        prompt_tokens=base.prompt_tokens + other.prompt_tokens,
        cached_tokens=base.cached_tokens + other.cached_tokens,
        completion_tokens=base.completion_tokens + other.completion_tokens,
        total_tokens=base.total_tokens + other.total_tokens,
    )


def prefix_fingerprint(messages: list[dict[str, Any]], *, max_messages: int = 3) -> str:
    """Hash the stable prompt prefix for event correlation."""
    sample = messages[:max_messages]
    blob = json.dumps(sample, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def derive_prompt_cache_key(workspace_id: str, session_id: str, model: str) -> str:
    """Stable key so providers can reuse prefix KV across turns in one session."""
    raw = f"{workspace_id}:{session_id}:{model}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def supports_prompt_cache_key(provider: str) -> bool:
    """Providers where we pass prompt_cache_key to the chat API."""
    return provider in {"openai", "vllm"}


def first_user_message_index(messages: list[dict[str, Any]]) -> int | None:
    """Index of the first user message, if any."""
    for idx, msg in enumerate(messages):
        if msg.get("role") == "user":
            return idx
    return None


def stable_prefix_message_count(messages: list[dict[str, Any]]) -> int:
    """Messages at the start that should stay byte-identical for prefix cache hits."""
    idx = first_user_message_index(messages)
    if idx is None:
        return 0
    return idx + 1


def prefix_messages_unchanged(
    before: list[dict[str, Any]],
    after: list[dict[str, Any]],
    *,
    prefix_count: int,
) -> bool:
    if prefix_count <= 0:
        return False
    if len(before) < prefix_count or len(after) < prefix_count:
        return False
    return before[:prefix_count] == after[:prefix_count]


def compaction_cache_invalidated(
    *,
    cache_enabled: bool,
    stable_prefix_preserved: bool,
) -> bool:
    """True when compaction breaks the provider prefix cache."""
    if not cache_enabled:
        return False
    return not stable_prefix_preserved
