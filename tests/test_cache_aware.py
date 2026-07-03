"""Tests for cache-aware compaction and cache-prefix benchmark."""

from __future__ import annotations

from unittest.mock import MagicMock

from nirmaan.bench_cache import run_cache_bench_mock, simulate_session_compaction
from nirmaan.cache import (
    compaction_cache_invalidated,
    prefix_messages_unchanged,
    stable_prefix_message_count,
)
from nirmaan.context import CompactionState, maybe_compact


def _long_session_messages() -> list[dict]:
    messages = [{"role": "user", "content": "Original task request."}]
    for i in range(6):
        messages.append({"role": "assistant", "content": "x" * 500})
        messages.append({"role": "user", "content": f"step {i}"})
    return messages


def test_cache_aware_compaction_preserves_first_user_message():
    llm = MagicMock()
    llm.complete.return_value = "summary"
    state = CompactionState(original_user_request="Original task request.")
    before = _long_session_messages()

    updated, meta = maybe_compact(
        llm,
        "test",
        before,
        state,
        max_context_tokens=100,
        force_boundary=True,
        ignore_threshold=True,
        cache_aware=True,
        cache_enabled=True,
    )

    assert meta.did_compact
    assert meta.stable_prefix_preserved
    assert meta.cache_invalidated is False
    assert updated[0] == before[0]
    assert prefix_messages_unchanged(before, updated, prefix_count=1)


def test_naive_compaction_invalidates_prefix_cache():
    llm = MagicMock()
    llm.complete.return_value = "summary"
    state = CompactionState(original_user_request="Original task request.")
    before = _long_session_messages()

    updated, meta = maybe_compact(
        llm,
        "test",
        before,
        state,
        max_context_tokens=100,
        force_boundary=True,
        ignore_threshold=True,
        cache_aware=False,
        cache_enabled=True,
    )

    assert meta.did_compact
    assert meta.stable_prefix_preserved is False
    assert meta.cache_invalidated is True
    assert updated[0] != before[0]


def test_stable_prefix_message_count():
    messages = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "ok"}]
    assert stable_prefix_message_count(messages) == 1


def test_compaction_cache_invalidated_when_cache_disabled():
    assert compaction_cache_invalidated(cache_enabled=False, stable_prefix_preserved=False) is False
    assert compaction_cache_invalidated(cache_enabled=True, stable_prefix_preserved=True) is False
    assert compaction_cache_invalidated(cache_enabled=True, stable_prefix_preserved=False) is True


def test_cache_bench_mock_suite_passes():
    report = run_cache_bench_mock()
    assert report.suite == "cache-prefix"
    assert len(report.results) == 3
    assert all(r.success for r in report.results)


def test_simulate_session_compaction_metrics():
    aware = simulate_session_compaction(cache_aware=True)
    naive = simulate_session_compaction(cache_aware=False)
    assert aware.compactions >= 1
    assert aware.prefix_invalidations == 0
    assert naive.prefix_invalidations >= 1
