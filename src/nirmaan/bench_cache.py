"""Multi-turn prefix cache benchmark — mock simulation and optional live runs."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from nirmaan.agent import Agent, AgentConfig, build_system_message
from nirmaan.bench import BenchReport, BenchResult
from nirmaan.cache import prefix_fingerprint, prefix_messages_unchanged
from nirmaan.config import AblationConfig, apply_cli_overrides, load_config
from nirmaan.context import CompactionState, estimate_tokens, maybe_compact
from nirmaan.env import load_env_files
from nirmaan.events import EventLog
from nirmaan.llm import LLMClient, build_llm_config
from nirmaan.observations import build_observation
from nirmaan.sanitization import sanitize_tool_output
from nirmaan.tools import build_tool_registry

CACHE_PREFIX_SUITE = "cache-prefix"


@dataclass
class CacheSimMetrics:
    turns: int
    compactions: int
    tokens_saved: int
    prefix_invalidations: int
    stable_prefix_hits: int
    avg_cached_prefix_tokens: int

    def to_notes(self) -> str:
        return (
            f"turns={self.turns} compactions={self.compactions} "
            f"tokens_saved={self.tokens_saved} "
            f"prefix_invalidations={self.prefix_invalidations} "
            f"stable_prefix_hits={self.stable_prefix_hits} "
            f"avg_cached_prefix_tokens={self.avg_cached_prefix_tokens}"
        )


def _synthetic_messages(*, turns: int, chunk_chars: int = 600) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": "Build the cache-aware compaction feature."},
    ]
    for i in range(turns):
        messages.append(
            {
                "role": "assistant",
                "content": f"Working on step {i}: " + ("y" * chunk_chars),
            }
        )
        messages.append({"role": "user", "content": f"Continue with subtask {i}."})
    return messages


def simulate_session_compaction(
    *,
    turns: int = 8,
    max_context_tokens: int = 900,
    cache_aware: bool = True,
    cache_enabled: bool = True,
) -> CacheSimMetrics:
    """Simulate a long session with repeated compactions; no LLM required."""
    llm = MagicMock()
    llm.complete.return_value = "Summarized prior work on cache-aware compaction."
    state = CompactionState(original_user_request="Build the cache-aware compaction feature.")
    messages = _synthetic_messages(turns=turns)

    compactions = 0
    tokens_saved = 0
    prefix_invalidations = 0
    stable_prefix_hits = 0
    cached_prefix_total = 0

    for _ in range(3):
        before = list(messages)
        prefix_count = 1 if cache_aware else 0
        updated, meta = maybe_compact(
            llm,
            "mock",
            messages,
            state,
            max_context_tokens=max_context_tokens,
            force_boundary=True,
            ignore_threshold=True,
            cache_aware=cache_aware,
            cache_enabled=cache_enabled,
        )
        if not meta.did_compact:
            break
        compactions += 1
        tokens_saved += max(0, meta.before_tokens - meta.after_tokens)
        if meta.cache_invalidated:
            prefix_invalidations += 1
        if meta.stable_prefix_preserved:
            stable_prefix_hits += 1
            if prefix_messages_unchanged(before, updated, prefix_count=prefix_count):
                cached_prefix_total += estimate_tokens(updated[:prefix_count])
        messages = updated
        messages.extend(
            [
                {"role": "assistant", "content": "z" * 500},
                {"role": "user", "content": "Keep going."},
            ]
        )

    avg_prefix = cached_prefix_total // compactions if compactions else 0
    return CacheSimMetrics(
        turns=turns,
        compactions=compactions,
        tokens_saved=tokens_saved,
        prefix_invalidations=prefix_invalidations,
        stable_prefix_hits=stable_prefix_hits,
        avg_cached_prefix_tokens=avg_prefix,
    )


def run_cache_bench_mock(
    ablation: AblationConfig | None = None,
    *,
    workspace: Path | None = None,
) -> BenchReport:
    """Compare cache-aware vs naive compaction on synthetic multi-turn history."""
    _ = workspace
    abl = ablation or AblationConfig()
    aware = simulate_session_compaction(cache_aware=True, cache_enabled=True)
    naive = simulate_session_compaction(cache_aware=False, cache_enabled=True)

    report = BenchReport(
        suite=CACHE_PREFIX_SUITE,
        ablation={
            "compaction": abl.compaction,
            "cache_aware_compaction": True,
        },
    )

    aware_ok = (
        aware.compactions >= 1
        and aware.stable_prefix_hits >= 1
        and aware.prefix_invalidations == 0
    )
    report.results.append(
        BenchResult(
            suite=CACHE_PREFIX_SUITE,
            task_id="cache-aware-compact",
            success=aware_ok,
            duration_ms=1,
            tool_calls=0,
            tokens=aware.tokens_saved,
            notes=aware.to_notes(),
        )
    )

    naive_ok = naive.compactions >= 1 and naive.prefix_invalidations >= naive.compactions
    report.results.append(
        BenchResult(
            suite=CACHE_PREFIX_SUITE,
            task_id="naive-compact",
            success=naive_ok,
            duration_ms=1,
            tool_calls=0,
            tokens=naive.tokens_saved,
            notes=naive.to_notes(),
        )
    )

    savings_delta = aware.tokens_saved - naive.tokens_saved
    report.results.append(
        BenchResult(
            suite=CACHE_PREFIX_SUITE,
            task_id="token-savings-parity",
            success=abs(savings_delta) <= max(aware.tokens_saved, 1) * 0.15,
            duration_ms=1,
            tool_calls=0,
            tokens=savings_delta,
            notes=f"aware_minus_naive={savings_delta}",
        )
    )
    return report


def run_cache_bench_live(
    workspace: Path,
    args: Any,
    *,
    mock_llm: Any | None = None,
) -> BenchReport:
    """Run three agent turns and aggregate cache_stats from the event log."""
    load_env_files(workspace)
    app_config = load_config(workspace, config_path=Path(args.config) if args.config else None)
    app_config = apply_cli_overrides(app_config, args)

    if mock_llm is None:
        llm = LLMClient(
            build_llm_config(
                app_config.provider or args.provider,
                model=app_config.model or args.model,
                api_key=app_config.api_key or args.api_key,
                base_url=app_config.base_url or args.base_url,
            )
        )
    else:
        llm = mock_llm

    event_log = EventLog(workspace, "cache-bench")
    registry = build_tool_registry(workspace, include_subagent=False)
    from nirmaan.cache import derive_prompt_cache_key

    cache_key = None
    if app_config.cache.enabled:
        cache_key = app_config.cache.prompt_cache_key or derive_prompt_cache_key(
            workspace.name,
            "cache-bench",
            llm.config.model,
        )

    from nirmaan.context import ContextManager

    context_mgr = ContextManager(
        llm,
        llm.config.model,
        cache_aware_compaction=app_config.cache.cache_aware_compaction,
        cache_enabled=app_config.cache.enabled,
    )
    agent = Agent(
        llm,
        registry,
        AgentConfig(
            model=llm.config.model,
            yolo=True,
            temperature=app_config.temperature or 0.2,
            verbose=getattr(args, "verbose", False),
            prompt_cache_key=cache_key,
            cache_enabled=app_config.cache.enabled,
        ),
        sanitize_tool_output=sanitize_tool_output,
        observation_builder=lambda n, a, r: build_observation(n, a, r).for_model(),
        on_tool_executed=context_mgr.on_tool_executed,
        event_log=event_log,
        quiet=True,
    )

    report = BenchReport(
        suite=CACHE_PREFIX_SUITE,
        ablation={"live": True, "cache_enabled": app_config.cache.enabled},
    )
    prompts = [
        "Reply with exactly: cache-turn-1",
        "Reply with exactly: cache-turn-2",
        "Reply with exactly: cache-turn-3",
    ]

    total_cached = 0
    total_prompt = 0
    fingerprints: list[str] = []
    start = time.perf_counter()

    for idx, prompt in enumerate(prompts, start=1):
        context_mgr.on_user_message(prompt)
        agent.add_user_message(prompt)
        agent.system_extra = ""
        try:
            agent.run_turn()
        except Exception as exc:
            report.results.append(
                BenchResult(
                    suite=CACHE_PREFIX_SUITE,
                    task_id=f"live-turn-{idx}",
                    success=False,
                    duration_ms=int((time.perf_counter() - start) * 1000),
                    tool_calls=0,
                    tokens=0,
                    notes=str(exc),
                )
            )
            return report

        usage = agent.state.turn_usage
        total_cached += usage.cached_tokens
        total_prompt += usage.prompt_tokens
        api_msgs = [build_system_message()] + agent.state.messages
        fingerprints.append(prefix_fingerprint(api_msgs))

    duration_ms = int((time.perf_counter() - start) * 1000)
    events = event_log.read_all()
    cache_events = [e for e in events if e.get("kind") == "cache_stats"]
    hit_rate = (total_cached / total_prompt) if total_prompt else 0.0
    prefix_stable = len(fingerprints) >= 2 and fingerprints[0] == fingerprints[-1]

    report.results.append(
        BenchResult(
            suite=CACHE_PREFIX_SUITE,
            task_id="live-multi-turn",
            success=True,
            duration_ms=duration_ms,
            tool_calls=0,
            tokens=total_cached,
            notes=(
                f"prompt_tokens={total_prompt} cached_tokens={total_cached} "
                f"hit_rate={hit_rate:.2%} cache_stats_events={len(cache_events)} "
                f"prefix_stable={prefix_stable}"
            ),
        )
    )
    return report
