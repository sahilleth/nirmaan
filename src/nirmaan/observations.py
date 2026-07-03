"""Structured tool observations for analysis and benchmarking."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ToolObservation:
    tool: str
    ok: bool
    text: str
    structured: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self), default=str)

    def for_model(self) -> str:
        """Human + machine readable observation for the LLM context."""
        header = f'<observation tool="{self.tool}" ok="{str(self.ok).lower()}">'
        struct = json.dumps(self.structured, default=str)
        if len(struct) > 2000:
            struct = struct[:2000] + "…"
        return f"{header}\n{struct}\n{self.text}\n</observation>"


def _parse_shell(text: str) -> dict[str, Any]:
    exit_match = re.search(r"exit_code=(\d+)", text)
    return {
        "kind": "shell",
        "exit_code": int(exit_match.group(1)) if exit_match else None,
        "has_stdout": "stdout:" in text,
        "has_stderr": "stderr:" in text,
    }


def _parse_file_tool(text: str, path: str | None) -> dict[str, Any]:
    return {
        "kind": "file",
        "path": path,
        "bytes": len(text),
        "lines": text.count("\n") + 1 if text else 0,
    }


def build_observation(
    tool_name: str,
    args: dict[str, Any],
    result: str,
) -> ToolObservation:
    ok = not result.startswith("Error") and not result.startswith("Blocked")
    structured: dict[str, Any] = {"args": {k: v for k, v in args.items() if k != "__parse_error"}}

    if tool_name == "run_shell":
        structured.update(_parse_shell(result))
    elif tool_name in {"read_file", "write_file", "edit_file", "grep", "list_dir"}:
        structured.update(_parse_file_tool(result, args.get("path")))
    elif tool_name == "spawn_subagent":
        structured["kind"] = "subagent"
        structured["delegated"] = True

    return ToolObservation(tool=tool_name, ok=ok, text=result, structured=structured)
