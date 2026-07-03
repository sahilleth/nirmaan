# Prompt / KV cache

Nirmaan cannot run GPU KV tensors itself — it orchestrates **provider-side prefix caching** and logs reuse metrics for research.

## What is implemented

| Feature | Description |
|---------|-------------|
| **Stable system prefix** | `SAFETY_SYSTEM_BLOCK` is re-injected every API call (good for prefix cache) |
| **`prompt_cache_key`** | Auto-derived per session (`workspace + session_id + model`) on OpenAI / vLLM |
| **`cache_stats` events** | Logged each turn: `cached_tokens`, `cache_hit_rate`, `prefix_fingerprint` |
| **Cache-aware compaction** | Keeps the first user message byte-identical; sets `stable_prefix_preserved` on `compact` events |
| **Compaction flag** | `cache_invalidated: false` when prefix preserved; `true` for legacy naive wrap |
| **CLI** | `[tokens]` line shows `cached=N (X% prefix hit)` when the API reports it |

## Config (`nirmaan.yaml`)

```yaml
cache:
  enabled: true
  prompt_cache_key: null   # null = auto per session
  stable_system: true
  log_stats: true
  cache_aware_compaction: true
```

Disable: `--no-cache` or `cache.enabled: false`

## Provider support

| Provider | `prompt_cache_key` | `cached_tokens` in usage |
|----------|--------------------|---------------------------|
| **OpenAI** | Yes | Yes (automatic prompt caching) |
| **vLLM** | Yes (OpenAI-compatible) | Yes if server prefix caching enabled |
| **Groq** | No | Depends on model; may be 0 |
| **Ollama** | No | Typically not exposed |

### vLLM local setup

Start vLLM with prefix caching:

```bash
vllm serve Qwen/Qwen2.5-Coder-7B-Instruct --enable-prefix-caching
./nirmaan --provider vllm --model Qwen/Qwen2.5-Coder-7B-Instruct
```

Run **multiple turns in the same session** — turn 2+ should show non-zero `cached_tokens` in events when the prefix matches.

## Events

```json
{"kind": "cache_stats", "data": {
  "prompt_tokens": 4500,
  "cached_tokens": 3200,
  "cache_hit_rate": 0.7111,
  "prefix_fingerprint": "a1b2c3d4e5f6",
  "prompt_cache_key": "..."
}}
```

View in trace viewer or export:

```bash
./nirmaan bench export-traces
```

## Compaction vs cache

Compaction rewrites middle history. **Cache-aware compaction** (default) keeps the first user message unchanged so the provider can still match the stable prefix (system + first user turn).

```json
{"kind": "compact", "data": {
  "before_tokens": 12000,
  "after_tokens": 4200,
  "cache_invalidated": false,
  "stable_prefix_preserved": true,
  "stable_prefix_messages": 1
}}
```

Disable cache-aware compaction: `cache.cache_aware_compaction: false` in `nirmaan.yaml`.

## Benchmark: `cache-prefix`

Mock simulation (no LLM):

```bash
./nirmaan bench run --suite cache-prefix
```

Live multi-turn cache measurement (real API):

```bash
./nirmaan bench run --suite cache-prefix --live --provider openai
```

Reports compare cache-aware vs naive compaction and aggregate `cached_tokens` across three turns.

## Limits (honest)

- Nirmaan does **not** manage GPU KV blocks directly
- Groq/Ollama may report `cached_tokens=0` even when inference is fast
- Changing `system_extra` (skills) mid-session changes the prefix → cache miss

See [COMPACTION.md](COMPACTION.md) for the compaction algorithm.
