# Changelog

## 0.9.0

- Prompt / KV cache: `cache.py`, `CacheSettings`, `--no-cache`
- Auto `prompt_cache_key` per session on OpenAI / vLLM
- `cache_stats` events with `cached_tokens`, `cache_hit_rate`, prefix fingerprint
- **Cache-aware compaction**: preserves first user message; `stable_prefix_preserved` on compact events
- **`cache-prefix` benchmark**: mock simulation + optional `--live` multi-turn cache measurement
- Research export labels for cache metrics; docs in `docs/CACHE.md`

## 0.8.0

- Fix plugin skill discovery (`.nirmaan/plugins/skills/`)
- Expand live benchmarks to 10 tasks (5 HumanEval-mini + 5 SWE-lite-mini)
- Wire sandbox into live bench runs; honest Linux sandbox docs
- Closed-loop policy actions (auto-compact, require approval)
- Mock bench validates wiring instead of always passing
- Research trace export with richer labels; `nirmaan bench compare`
- CLI: `sessions show`, `graph query|related`, `--no-sandbox`, `--no-graph`
- `related_files` tool; graph tools respect `--no-graph`
- Tests for runtime, verification, research, policy actions
- OSS: LICENSE, CONTRIBUTING, CHANGELOG

## 0.7.0

- Sandbox, project graph, policy learning, live bench (minimal)
- One-command `./demo` with embedded trace viewer

## 0.6.0

- Unified config, observations, memory, replay, telemetry, Docker, docs

## 0.5.0

- Model-agnostic LLM client (Groq, OpenAI, vLLM, Ollama)
