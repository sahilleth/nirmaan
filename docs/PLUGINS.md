# Plugin patterns

Reference hooks and skills ship under `.nirmaan/`.

## Hooks (`hooks.json`)

Scripts receive JSON on stdin. Env: `NIRMAAN_HOOK_PHASE`, `NIRMAAN_WORKSPACE`.

```json
{
  "pre_tool": [".nirmaan/plugins/hooks/ruff_pre_tool.sh"],
  "post_turn": [".nirmaan/plugins/hooks/ci_post_turn.sh"]
}
```

Exit non-zero on `pre_tool` / `pre_turn` to block.

## Skills (`.nirmaan/skills/*.md` and `.nirmaan/plugins/skills/*.md`)

Both directories are scanned. YAML frontmatter: `name`, `description`, `triggers`.

Activate: `/skill load NAME` or auto-trigger from user message keywords.

## MCP (`mcp.servers` in nirmaan.yaml)

Persistent sessions via `MCPBridge` — one connection per server for the process lifetime.

## Bundled examples

| Plugin | Type | Purpose |
|--------|------|---------|
| `plugins/hooks/ruff_pre_tool.sh` | pre_tool | Block ruff failures before edit |
| `plugins/hooks/ci_post_turn.sh` | post_turn | Log turn completion |
| `plugins/skills/test-runner.md` | skill | pytest guidance |
| `plugins/skills/security-review.md` | skill | threat-focused review |

See [CURRICULUM.md](CURRICULUM.md) for hands-on exercises.
