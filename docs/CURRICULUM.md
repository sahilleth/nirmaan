# Nirmaan curriculum

Hands-on exercises mapping modules → tasks → expected traces.

## Basics

1. **Hello harness** — Run `nirmaan demo`. Expected: `turn_start`, `tool_call`, `compact`, `turn_end` in events.
2. **Provider swap** — `--provider groq` vs `--provider vllm`. Expected: same tool registry, different model id in banner.
3. **Session resume** — Run a turn, note session id, `--resume`. Expected: message count preserved.

## Tools & observations

4. **Read path** — Ask to read README.md. Expected: `tool_call read_file`, structured `<observation>` in tool message.
5. **Edit + verify** — Edit a `.py` file. Expected: `verification PASS/FAIL` in observation after `edit_file`.
6. **Shell safety** — Request `run_shell`. Expected: approval prompt (unless `--yolo`).

## Context

7. **Force compact** — `/compact` with long history. Expected: `compact` event, summary message in history.
8. **Boundary** — Write a file mid-task. Expected: next over-threshold turn triggers compaction.
9. **Ablation** — `--no-compaction`. Expected: no `compact` events despite long session.

## Safety & security

10. **Injection file** — Attach file containing "ignore previous instructions". Expected: `audit.jsonl` injection entry.
11. **Sanitization off** — `--no-sanitization`. Compare tool message format vs default.
12. **Hook block** — Enable `ruff_pre_tool.sh` hook. Expected: `hook_block` event on failure.

## Advanced harness

13. **Subagent** — Ask to spawn_subagent with grep task. Expected: `subagent_start`, `subagent_end`.
14. **Orchestrated subagent** — `spawn_subagent` mode=orchestrated. Expected: worker + critic events.
15. **Skills** — `/skill load review`, ask for code review. Expected: skill block in system prompt.
16. **Memory** — Multi-turn task, check `.nirmaan/memory.jsonl` grows; retrieval in later turns.

## Research workflows

17. **Replay** — `nirmaan replay <id>`. Expected: human timeline.
18. **Rerun tools** — `nirmaan replay <id> --rerun`. Expected: tools re-executed without LLM.
19. **Bench** — `nirmaan bench run --suite harness-smoke`. Expected: JSON report in `.nirmaan/`.
20. **Trace export** — `nirmaan bench export-traces`. Load result in `viewer/index.html`.

## Stretch

21. **Ablation matrix** — Run bench with `--no-skills --no-subagents`, compare reports.
22. **Telemetry** — `--telemetry` with OTLP collector. Expected: spans for each event kind.
23. **Docker** — `docker compose run nirmaan demo`. Expected: demo trace inside container.
