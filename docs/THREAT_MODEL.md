# Threat model

## Assets

- User workspace files and secrets in `.env`
- Session history and event traces
- LLM API keys in environment

## Trust boundaries

| Trusted | Untrusted |
|---------|-----------|
| User typed input | File contents read by tools |
| nirmaan system prompt | Tool output returned to model |
| Hook scripts you author | MCP server responses |

## Controls

1. **Safety tiers** — safe / mutating / dangerous tools with approval
2. **Sanitization** — `<tool_output>` wrapping + injection phrase warnings
3. **Structured observations** — separate metadata from raw text
4. **Security audit log** — `.nirmaan/audit.jsonl` on pattern hits
5. **Hooks** — block `pre_tool` / `pre_turn` on policy violation
6. **`--safe-only`** — read-only tool subset

## Out of scope (future)

- Full container orchestration beyond Docker Compose profile
- Full SWE-bench dataset download — use `nirmaan bench run --live` mini suites + external evaluators

## v0.7 controls

7. **Sandbox allowlist** — `run_shell` restricted to safe command prefixes (+ optional seccomp / sandbox-exec)
8. **Project graph** — symbol hints injected into system context; `find_symbol` tool
9. **Learned policy** — offline logistic hints from session traces (`nirmaan policy train`)

## Recommended deployment

- Run mutating agents in Docker with minimal volume mounts
- Never commit `.env` or session files with secrets
- Enable hooks for CI/ruff on `pre_tool` for `run_shell`
