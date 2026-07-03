"""Replay and deterministic re-execution of session events."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from nirmaan.tools import ToolDefinition, execute_tool


@dataclass
class RerunResult:
    tool_calls_replayed: int
    results: list[dict[str, Any]]
    errors: list[str]


def extract_tool_calls(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for event in events:
        if event.get("kind") != "tool_call":
            continue
        data = event.get("data", {})
        calls.append(
            {
                "name": data.get("name"),
                "arguments": data.get("arguments", {}),
                "ts": event.get("ts"),
            }
        )
    return calls


def rerun_tool_calls(
    events: list[dict[str, Any]],
    registry: dict[str, ToolDefinition],
    *,
    dry_run: bool = False,
) -> RerunResult:
    """Re-execute recorded tool calls without calling the LLM."""
    results: list[dict[str, Any]] = []
    errors: list[str] = []
    for call in extract_tool_calls(events):
        name = call.get("name")
        args = call.get("arguments") or {}
        if not isinstance(name, str):
            errors.append(f"Invalid tool call record: {call}")
            continue
        if dry_run:
            results.append({"tool": name, "arguments": args, "dry_run": True})
            continue
        if name not in registry:
            msg = f"Unknown tool: {name}"
            errors.append(msg)
            results.append({"tool": name, "error": msg})
            continue
        output = execute_tool(registry, name, args)
        results.append({"tool": name, "arguments": args, "result": output})
    return RerunResult(
        tool_calls_replayed=len(results),
        results=results,
        errors=errors,
    )


def format_rerun_report(result: RerunResult) -> str:
    lines = [f"Replayed {result.tool_calls_replayed} tool call(s)"]
    if result.errors:
        lines.append(f"Errors ({len(result.errors)}):")
        lines.extend(f"  - {e}" for e in result.errors)
    for item in result.results[:20]:
        preview = json.dumps(item, default=str)
        if len(preview) > 120:
            preview = preview[:120] + "…"
        lines.append(f"  {preview}")
    if len(result.results) > 20:
        lines.append(f"  … and {len(result.results) - 20} more")
    return "\n".join(lines)
