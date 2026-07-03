"""Tests for prompt / KV cache helpers."""

from __future__ import annotations

from types import SimpleNamespace

from nirmaan.cache import (
    derive_prompt_cache_key,
    extract_cache_stats,
    prefix_fingerprint,
    supports_prompt_cache_key,
)


def test_extract_cache_stats_from_object():
    usage = SimpleNamespace(
        prompt_tokens=1000,
        completion_tokens=200,
        total_tokens=1200,
        prompt_tokens_details=SimpleNamespace(cached_tokens=800),
    )
    stats = extract_cache_stats(usage)
    assert stats.cached_tokens == 800
    assert stats.cache_hit_rate == 0.8


def test_extract_cache_stats_from_dict():
    stats = extract_cache_stats(
        {
            "prompt_tokens": 500,
            "completion_tokens": 50,
            "total_tokens": 550,
            "prompt_tokens_details": {"cached_tokens": 400},
        }
    )
    assert stats.cached_tokens == 400


def test_derive_prompt_cache_key_stable():
    a = derive_prompt_cache_key("ws", "sess1", "gpt-4o-mini")
    b = derive_prompt_cache_key("ws", "sess1", "gpt-4o-mini")
    c = derive_prompt_cache_key("ws", "sess2", "gpt-4o-mini")
    assert a == b
    assert a != c


def test_prefix_fingerprint_changes_with_content():
    m1 = [{"role": "system", "content": "a"}]
    m2 = [{"role": "system", "content": "b"}]
    assert prefix_fingerprint(m1) != prefix_fingerprint(m2)


def test_supports_prompt_cache_key():
    assert supports_prompt_cache_key("openai")
    assert supports_prompt_cache_key("vllm")
    assert not supports_prompt_cache_key("groq")
