# Nirmaan

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**A model-agnostic terminal agent harness for coding tasks — fully instrumented for research on compaction, safety, and delegation.**

Nirmaan is not a thin chat wrapper. Every turn produces structured traces, optional verification, episodic memory, and ablation toggles. Swap providers without changing the agent loop: **Groq**, **OpenAI**, **vLLM**, or **Ollama**.

```bash
git clone https://github.com/sahilleth/nirmaan.git
cd nirmaan
./demo    # install + mock session + trace viewer — no API key required
```

---

## Why Nirmaan

| You get | What it means |
|---------|----------------|
| **One agent loop, four providers** | Same tools, compaction, events, hooks, and skills everywhere |
| **Append-only event traces** | Every turn, tool call, compaction, and cache stat lands in `events.jsonl` |
| **Boundary-aware compaction** | Summarize old history at natural subgoal boundaries — cache-aware by default |
| **Closed-loop policy** | Session hints that can trigger compaction or require approval |
| **Benchmarks + ablations** | Mock wiring checks, live HumanEval/SWE-lite tasks, trace export |
| **Research-ready artifacts** | Replay sessions, compare bench reports, export labeled datasets |

Built for people who want to **study agent behavior**, not just run one.

---

## Quick start

**Fastest path** — one command from the repo root:

```bash
git clone https://github.com/sahilleth/nirmaan.git
cd nirmaan
./demo
```

This creates `.venv` if needed, installs Nirmaan, writes a mock trace (8 events), and opens the trace viewer. **No HTTP server required** — the viewer loads embedded `demo-data.js`.

### Install

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .            # core agent
pip install -e ".[dev]"     # + pytest, ruff
pip install -e ".[mcp]"     # + MCP tool servers
pip install -e ".[otel]"    # + OpenTelemetry export
pip install -e ".[dev,mcp,otel]"   # everything
```

**Run the agent** (use `./nirmaan` to auto-activate the venv, or `pip install -e .` and call `nirmaan` directly):

```bash
export GROQ_API_KEY=gsk_...    # default provider
./nirmaan
```

Optional config:

```bash
cp nirmaan.yaml.example nirmaan.yaml
```

Verify install:

```bash
./nirmaan --help
./nirmaan demo
```

---

## Providers

| Provider | Flag | Auth / URL |
|----------|------|------------|
| **Groq** | `--provider groq` *(default)* | `GROQ_API_KEY` |
| **OpenAI** | `--provider openai` | `OPENAI_API_KEY`, optional `OPENAI_BASE_URL` |
| **vLLM** | `--provider vllm` | `VLLM_BASE_URL` (default `http://localhost:8000/v1`) |
| **Ollama** | `--provider ollama` | `OLLAMA_BASE_URL` (default `http://localhost:11434/v1`) |

Default models (override with `--model`):

| Provider | Default model |
|----------|---------------|
| groq | `openai/gpt-oss-120b` |
| openai | `gpt-4o-mini` |
| vllm | `Qwen/Qwen2.5-Coder-7B-Instruct` |
| ollama | `qwen2.5-coder:7b` |

**Groq (default)**

```bash
export GROQ_API_KEY=gsk_your_key_here
./nirmaan
```

**OpenAI**

```bash
export OPENAI_API_KEY=sk-...
./nirmaan --provider openai --model gpt-4o-mini
```

**vLLM (local)**

```bash
# Terminal 1
vllm serve Qwen/Qwen2.5-Coder-7B-Instruct \
  --enable-auto-tool-choice --tool-call-parser hermes

# Terminal 2
./nirmaan --provider vllm --model Qwen/Qwen2.5-Coder-7B-Instruct
```

**Ollama**

```bash
ollama serve
./nirmaan --provider ollama --model qwen2.5-coder:7b
```

API keys can also live in `.env` or `.nirmaan/.env` in your workspace. Override with `--api-key` and `--base-url`.

---

## Usage

### Interactive agent

```bash
./nirmaan
./nirmaan --provider groq --model openai/gpt-oss-120b
./nirmaan --temperature 0.2 --max-context-tokens 8000
./nirmaan --yolo          # skip all tool confirmations
./nirmaan --safe-only     # read-only tools only
./nirmaan --resume <id>   # partial session id match works
./nirmaan --workspace /path/to/project
./nirmaan --verbose       # debug API failures
```

Attach files inline with `@path`:

```text
Explain @src/nirmaan/agent.py
Review @"path/with spaces/file.py"
```

### REPL slash commands

Handled locally — never sent to the model:

| Command | Action |
|---------|--------|
| `/help` | Show slash commands |
| `/compact` | Force context compaction now |
| `/clear` | Reset conversation (keeps session file) |
| `/session` | Show session stats |
| `/sessions` | List saved sessions |
| `/model [name]` | Show or switch model |
| `/skill list` | List available skills |
| `/skill load NAME` | Activate a skill |
| `/exit`, `/quit` | Exit |

### CLI commands

```bash
./nirmaan demo                          # mock trace, no API key
./nirmaan sessions list
./nirmaan sessions show <id>
./nirmaan replay <id>                   # timeline
./nirmaan replay <id> --rerun           # re-execute tool calls
./nirmaan bench list
./nirmaan bench run --suite harness-smoke
./nirmaan bench run --live --suite humaneval-mini
./nirmaan bench run --suite cache-prefix
./nirmaan bench export-traces
./nirmaan bench compare .nirmaan/bench-*.json
./nirmaan graph index
./nirmaan graph query Agent
./nirmaan graph related agent.py
./nirmaan policy train
./nirmaan policy eval
```

### Trace viewer

Opened automatically by `./demo`. Or open manually after running `nirmaan demo`:

```bash
open viewer/index.html    # macOS
```

Events timeline: turns, tool calls, compactions, cache stats, verification, errors.

---

## Features

### Agent core

- **Streaming tool loop** with malformed tool-call retries (up to 3, decreasing temperature)
- **Tools**: `read_file`, `write_file`, `edit_file`, `list_dir`, `grep`, `run_shell`, `find_symbol`, `related_files`, `spawn_subagent`
- **Safety tiers**: safe / mutating / dangerous — confirm before mutating or shell commands
- **Output sanitization**: tool results wrapped and scanned for injection patterns
- **Loop detection**: stops repeated identical tool calls

### Context & memory

- **Token estimation** with compaction at subgoal boundaries (file writes, successful shell, new user turns, every 8 tool calls)
- **Cache-aware compaction** (v0.9): preserves the first user message byte-identical so provider prefix cache can still hit
- **Pinned system prompt**: `SAFETY_SYSTEM_BLOCK` re-injected every API call, never summarized away
- **Episodic memory**: retrieval-augmented context beyond compaction summaries

### Prompt / KV cache (v0.9)

Nirmaan orchestrates **provider-side prefix caching** and logs reuse metrics — it does not manage GPU KV tensors directly.

```bash
./nirmaan --provider openai     # prompt_cache_key + cached_tokens in usage
./nirmaan --provider vllm       # start vLLM with --enable-prefix-caching
./nirmaan bench run --suite cache-prefix              # mock compaction simulation
./nirmaan bench run --suite cache-prefix --live       # 3-turn live cache measurement
./nirmaan --no-cache            # disable cache key + stats
```

Multi-turn sessions on OpenAI/vLLM show `cached=N (X% prefix hit)` in the CLI and `cache_stats` events. Groq may report `cached_tokens=0`.

See [docs/CACHE.md](docs/CACHE.md) for provider support and compaction tradeoffs.

### Research & evaluation

- **Benchmark suites**: `harness-smoke`, `stress-loop`, `stress-injection`, `mini-repair`, `cache-prefix`
- **Live eval**: `humaneval-mini` (5 tasks), `swe-lite-mini` (5 tasks) with sandbox wiring
- **Ablation flags** in `nirmaan.yaml`: toggle compaction, sanitization, skills, memory, verification, subagents
- **Trace export** with research labels; **bench compare** for ablation reports
- **Offline policy learning**: logistic model trained from session traces

### Extensibility

| Mechanism | Location |
|-----------|----------|
| Hooks | `.nirmaan/hooks.json` — scripts on pre/post turn and tool |
| Skills | `.nirmaan/skills/` and `.nirmaan/plugins/skills/` |
| MCP tools | `--mcp` and `.nirmaan/mcp.json` — see [MCP integration](#mcp-integration) |
| OpenTelemetry | `--telemetry` or `telemetry:` in config — see [OpenTelemetry](#opentelemetry) |
| Plugins | See [docs/PLUGINS.md](docs/PLUGINS.md) |
| Subagents | `spawn_subagent` — bounded read-only delegate (worker/critic roles) |

Example configs: `.nirmaan/hooks.json.example`, `.nirmaan/mcp.json.example`, `.nirmaan/skills/review.md`

### MCP integration

Connect external tools via the [Model Context Protocol](https://modelcontextprotocol.io/). MCP servers run as stdio subprocesses; Nirmaan keeps one persistent session per server for the agent lifetime.

**1. Install the extra**

```bash
pip install -e ".[mcp]"
```

**2. Configure servers** — copy the example and edit:

```bash
cp .nirmaan/mcp.json.example .nirmaan/mcp.json
```

```json
{
  "servers": {
    "filesystem": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "."],
      "env": {}
    }
  }
}
```

Or inline in `nirmaan.yaml`:

```yaml
features:
  mcp: true

mcp:
  servers:
    filesystem:
      command: npx
      args: ["-y", "@modelcontextprotocol/server-filesystem", "."]
      env: {}
```

**3. Run with MCP tools loaded**

```bash
./nirmaan --mcp
```

Discovered tools are registered as `mcp_<server>_<tool>` (safe tier, auto-execute). Requires Node.js for `npx`-based servers, or any stdio MCP server on your `PATH`.

### OpenTelemetry

Export session events (turns, tool calls, compactions, errors) as OTLP HTTP traces for Jaeger, Grafana Tempo, Honeycomb, etc.

**1. Install the extra**

```bash
pip install -e ".[otel]"
```

**2. Enable export** — CLI or config:

```bash
./nirmaan --telemetry
```

```yaml
features:
  telemetry: true   # enables export (telemetry.endpoint still required)

telemetry:
  service_name: nirmaan
  endpoint: http://localhost:4318/v1/traces
  headers: {}
```

Standard env vars are also supported: `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME`.

**3. Run a collector** (example with Docker):

```bash
docker run --rm -p 4318:4318 otel/opentelemetry-collector
```

Every `events.jsonl` entry is mirrored as a span (`nirmaan.turn_start`, `nirmaan.tool_call`, …) with session id and event payload attributes. Spans flush on clean exit.

### Sessions & persistence

Each run creates `.nirmaan/sessions/<timestamp>-<uuid>.json` plus `events.jsonl`. Sessions auto-save after every turn. Resume with `--resume <session_id>`.

Other artifacts:

| Path | Purpose |
|------|---------|
| `.nirmaan/sessions/<id>/events.jsonl` | Append-only trace |
| `.nirmaan/audit.jsonl` | Security events |
| `.nirmaan/memory.jsonl` | Episodic memory |
| `.nirmaan/traces.json` | Exported dataset |
| `.nirmaan/bench-*.json` | Benchmark reports |

---

## Configuration

Copy and edit `nirmaan.yaml.example`:

```yaml
provider: groq
model: openai/gpt-oss-120b
temperature: 0.3
max_context_tokens: 12000

features:
  compaction: true
  skills: true
  memory: true
  verification: true

cache:
  enabled: true
  cache_aware_compaction: true

sandbox:
  enabled: true

ablation:
  compaction: true
  sanitization: true
```

Useful CLI overrides: `--no-compaction`, `--no-cache`, `--no-sandbox`, `--no-graph`, `--no-policy-learn`.

Full reference: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [CHANGELOG.md](CHANGELOG.md)

---

## Architecture

```mermaid
flowchart TD
    U[User input] --> M[@file expansion + audit]
    M --> C{Compaction boundary?}
    C -->|over limit| CM[ContextManager compact]
    C -->|under limit| A
    CM --> A[Agent loop]
    A --> L[LLM stream]
    L --> S{Tool call?}
    S -->|yes| P[Safety approval]
    P --> T[Tool execution + sanitize]
    T --> V[Verification ruff/tests]
    V --> A
    S -->|no| E[Events + session save]
    E --> R[events.jsonl trace]
```

**Approval policy**

| Tool | Category | Default |
|------|----------|---------|
| `read_file`, `list_dir`, `grep` | safe | Auto-execute |
| `write_file`, `edit_file` | mutating | Confirm |
| `run_shell`, `spawn_subagent` | dangerous | Confirm + show command |

---

## Development

**Requirements:** Python 3.10+

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,mcp,otel]"

pytest                  # unit tests (115+)
pytest -m integration   # live LLM tests (needs API key or vLLM)
ruff check src tests
```

**Docker**

```bash
docker compose run --rm nirmaan demo
```

CI (`.github/workflows/ci.yml`): ruff + unit tests on Python 3.10–3.13. Optional live integration on `main` when `GROQ_API_KEY` is configured.

Contributing: [CONTRIBUTING.md](CONTRIBUTING.md)

---

## Documentation

| Doc | Topic |
|-----|-------|
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Layers, data flow, commands |
| [COMPACTION.md](docs/COMPACTION.md) | Boundary detection algorithm |
| [CACHE.md](docs/CACHE.md) | Prefix cache + cache-aware compaction |
| [THREAT_MODEL.md](docs/THREAT_MODEL.md) | Security assumptions |
| [PLUGINS.md](docs/PLUGINS.md) | Skills, hooks, plugin layout |
| [CURRICULUM.md](docs/CURRICULUM.md) | 20 hands-on exercises |
| [POSITIONING.md](docs/POSITIONING.md) | Design goals vs other harnesses |
| [INTERVIEW_GUIDE.md](docs/INTERVIEW_GUIDE.md) | End-to-end demo script for interviews |

---

## License

MIT — see [LICENSE](LICENSE).
