"""Safety and approval layer for tool execution."""

from __future__ import annotations

from typing import Any

from nirmaan.tools import ToolDefinition


def classify_tool(registry: dict[str, ToolDefinition], name: str) -> str:
    if name not in registry:
        return "dangerous"
    return registry[name].category


def format_tool_call(name: str, args: dict[str, Any], args_raw: str) -> str:
    if name == "run_shell":
        cmd = args.get("command", args_raw)
        return f"run_shell command:\n  {cmd}"
    if name == "write_file":
        path = args.get("path", "?")
        content = args.get("content", "")
        preview = content[:200] + ("…" if len(content) > 200 else "")
        return f"write_file path={path}\n  content preview: {preview!r}"
    if name == "edit_file":
        return (
            f"edit_file path={args.get('path', '?')}\n"
            f"  old_string: {args.get('old_string', '')!r}\n"
            f"  new_string: {args.get('new_string', '')!r}"
        )
    return f"{name}({args_raw})"


def make_approval_handler(
    registry: dict[str, ToolDefinition],
    *,
    yolo: bool = False,
    safe_only: bool = False,
):
    """Return a callable(name, args, args_raw) -> bool for Agent.approve_tool."""

    def approve(name: str, args: dict[str, Any], args_raw: str) -> bool:
        category = classify_tool(registry, name)

        if safe_only and category != "safe":
            print(f"[blocked] Tool '{name}' is not allowed in --safe-only mode.", flush=True)
            return False

        if category == "safe" or yolo:
            return True

        detail = format_tool_call(name, args, args_raw)
        if category == "dangerous":
            prompt = f"\n⚠ DANGEROUS tool — confirm execution?\n{detail}\nRun? [y/N] "
        else:
            prompt = f"\nMutating tool — confirm execution?\n{detail}\nProceed? [y/N] "

        try:
            answer = input(prompt).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\n[denied] Cancelled.", flush=True)
            return False

        return answer in {"y", "yes"}

    return approve
