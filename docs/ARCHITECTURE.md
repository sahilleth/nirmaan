# Architecture

See also: [COMPACTION.md](COMPACTION.md), [THREAT_MODEL.md](THREAT_MODEL.md), [PLUGINS.md](PLUGINS.md)

## Layers

```
CLI (cli.py)
  └─ Runtime (runtime.py) ← nirmaan.yaml + env + CLI flags
       ├─ LLMClient (llm.py) — Groq / OpenAI-compatible
       ├─ Agent (agent.py) — stream loop, tools, hooks, events
       ├─ ContextManager (context.py) — boundary compaction
       ├─ Observations (observations.py) — typed tool results
       ├─ Verification (verification.py) — ruff/tests after edits
       ├─ Memory (memory.py) — episodic retrieval
       ├─ Policy (policy.py) — hints + closed-loop actions
       ├─ PolicyLearn (policy_learn.py) — offline logistic model
       ├─ Sandbox (sandbox.py) — run_shell allowlist + macOS sandbox-exec
       ├─ ProjectGraph (project_graph.py) — symbol index + find_symbol tool
       ├─ BenchLive (bench_live.py) — HumanEval-mini / SWE-lite-mini eval
       ├─ Research (research.py) — labeled trace export + bench compare
       ├─ Security audit (security.py) — injection pattern log
       ├─ Subagents (subagents.py) — worker/critic orchestration
       ├─ MCPBridge (mcp_client.py) — persistent MCP sessions
       └─ Telemetry (telemetry.py) — OpenTelemetry spans
```

## Data artifacts

| Path | Purpose |
|------|---------|
| `.nirmaan/sessions/<id>.json` | Conversation + compaction state |
| `.nirmaan/sessions/<id>/events.jsonl` | Append-only trace |
| `.nirmaan/audit.jsonl` | Security events |
| `.nirmaan/memory.jsonl` | Episodic memory |
| `.nirmaan/traces.json` | Exported dataset |

## Request flow

1. User message → `@file` expansion → audit scan
2. Optional compaction at subgoal boundary
3. Skills + memory + policy injected into system prompt
4. Agent streams LLM response → tools → structured observations
5. Verification runs after mutating tools
6. Events + telemetry + session persist

## Commands

- `nirmaan` — interactive REPL
- `nirmaan demo` — mock trace (no API)
- `nirmaan replay <id> [--rerun]` — timeline or tool re-exec
- `nirmaan bench list|run|export-traces|compare` — benchmarks & dataset export
- `nirmaan graph index|query|related` — project symbol graph
- `nirmaan policy train|eval` — offline learned policy
- `nirmaan sessions list|show` — session management
- `./demo` — one-command install + mock trace + viewer
