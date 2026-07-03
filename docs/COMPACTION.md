# Compaction algorithm

## Goal

Keep session context under `max_context_tokens` while preserving subgoal outcomes.

## Token estimate

`estimate_tokens(messages)` ≈ total characters / 4 across message bodies and serialized tool_calls.

## Boundary detection

Compaction runs only when **both**:

1. `estimate_tokens(messages) >= max_context_tokens`
2. A **boundary** is pending (`_pending_boundary = True`)

Boundaries set on:

- New user message (`on_user_message`)
- Successful `write_file` / `edit_file`
- Successful `run_shell` (exit 0)
- Every `TOOL_CALLS_PER_BOUNDARY` (8) tool calls

## Algorithm (`maybe_compact`)

1. Split history into turn groups (each group starts at a user message)
2. If groups ≤ `PRESERVE_RECENT_TURNS + 1` (4), skip
3. Summarize older groups via LLM (`llm.complete`) with touched-files context
4. Rebuild messages:
   - `[Original request — preserved]` user block
   - `[Compacted history summary #N]` assistant block
   - Last `PRESERVE_RECENT_TURNS` groups verbatim
5. Emit `compact` event with before/after token counts

## Invariants

- `SAFETY_SYSTEM_BLOCK` is re-injected every API call — never stored in compacted history
- Touched files/commands preserved in summary and compaction state
- Force compact via `/compact` ignores token threshold

## Ablation

Disable with `--no-compaction` or `features.compaction: false` in `nirmaan.yaml`.
