"""Tool definitions and registry for the agent."""

from __future__ import annotations

import fnmatch
import os
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_SHELL_TIMEOUT = 120
MAX_GREP_MATCHES = 200
MAX_READ_BYTES = 512_000


@dataclass
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., str]
    category: str  # "safe" | "mutating" | "dangerous"


def _resolve_path(path: str, workspace: Path) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = workspace / p
    return p.resolve()


def resolve_path(path: str, workspace: Path) -> Path:
    """Public wrapper for path resolution used by @file mentions."""
    return _resolve_path(path, workspace)


def read_file(path: str, *, workspace: Path) -> str:
    target = _resolve_path(path, workspace)
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {target}")
    data = target.read_bytes()
    if len(data) > MAX_READ_BYTES:
        raise ValueError(
            f"File too large ({len(data)} bytes). Max is {MAX_READ_BYTES} bytes."
        )
    return data.decode("utf-8", errors="replace")


def write_file(path: str, content: str, *, workspace: Path) -> str:
    target = _resolve_path(path, workspace)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"Wrote {len(content)} bytes to {target}"


def edit_file(
    path: str, old_string: str, new_string: str, *, workspace: Path
) -> str:
    target = _resolve_path(path, workspace)
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {target}")
    text = target.read_text(encoding="utf-8")
    count = text.count(old_string)
    if count == 0:
        raise ValueError(
            f"old_string not found in {target}. Edit aborted — no changes made."
        )
    if count > 1:
        raise ValueError(
            f"old_string found {count} times in {target} (expected exactly 1). "
            "Edit aborted — no changes made."
        )
    updated = text.replace(old_string, new_string, 1)
    target.write_text(updated, encoding="utf-8")
    return f"Edited {target} (1 replacement)"


def list_dir(path: str, *, workspace: Path) -> str:
    target = _resolve_path(path, workspace)
    if not target.is_dir():
        raise NotADirectoryError(f"Not a directory: {target}")
    entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    lines: list[str] = []
    for entry in entries[:500]:
        kind = "dir" if entry.is_dir() else "file"
        lines.append(f"[{kind}] {entry.name}")
    if len(entries) > 500:
        lines.append(f"... ({len(entries) - 500} more entries truncated)")
    return "\n".join(lines) if lines else "(empty directory)"


def grep(pattern: str, path: str, *, workspace: Path) -> str:
    target = _resolve_path(path, workspace)
    if not target.exists():
        raise FileNotFoundError(f"Path not found: {target}")

    regex = re.compile(pattern)
    matches: list[str] = []

    def scan_file(file_path: Path) -> None:
        if len(matches) >= MAX_GREP_MATCHES:
            return
        try:
            text = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return
        for line_no, line in enumerate(text.splitlines(), start=1):
            if regex.search(line):
                if file_path.is_relative_to(workspace):
                    rel = file_path.relative_to(workspace)
                else:
                    rel = file_path
                matches.append(f"{rel}:{line_no}:{line.rstrip()}")
                if len(matches) >= MAX_GREP_MATCHES:
                    return

    if target.is_file():
        scan_file(target)
    else:
        skip_dirs = {".git", ".nirmaan", "__pycache__", "node_modules", ".venv", "venv"}
        for root, dirs, files in os.walk(target):
            dirs[:] = [d for d in dirs if d not in skip_dirs and not d.startswith(".")]
            for name in files:
                if fnmatch.fnmatch(name, "*.pyc"):
                    continue
                scan_file(Path(root) / name)
                if len(matches) >= MAX_GREP_MATCHES:
                    break

    if not matches:
        return "No matches found."
    header = ""
    if len(matches) >= MAX_GREP_MATCHES:
        header = f"(truncated at {MAX_GREP_MATCHES} matches)\n"
    return header + "\n".join(matches)


def run_shell(
    command: str,
    *,
    workspace: Path,
    timeout: int = DEFAULT_SHELL_TIMEOUT,
    sandbox_config: Any | None = None,
) -> str:
    if sandbox_config is not None:
        from nirmaan.sandbox import run_sandboxed_shell

        return run_sandboxed_shell(
            command,
            workspace=workspace,
            config=sandbox_config,
            timeout=timeout,
        )
    result = subprocess.run(
        command,
        shell=True,
        cwd=str(workspace),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    parts = [f"exit_code={result.returncode}"]
    if result.stdout:
        parts.append(f"stdout:\n{result.stdout.rstrip()}")
    if result.stderr:
        parts.append(f"stderr:\n{result.stderr.rstrip()}")
    return "\n".join(parts)


def related_files(path: str, *, workspace: Path, graph: Any | None = None) -> str:
    from nirmaan.project_graph import ProjectGraph, index_workspace
    from nirmaan.project_graph import related_files as graph_related

    g = graph or ProjectGraph.load(workspace)
    if not g.symbols:
        g = index_workspace(workspace)
        g.save(workspace)
    files = graph_related(g, path)
    if not files:
        return f"No importers found for '{path}'"
    lines = [f"Files importing or related to '{path}':"]
    lines.extend(f"  - {f}" for f in files)
    return "\n".join(lines)


def find_symbol(name: str, *, workspace: Path, graph: Any | None = None) -> str:
    from nirmaan.project_graph import ProjectGraph, index_workspace
    from nirmaan.project_graph import find_symbol as graph_find

    g = graph or ProjectGraph.load(workspace)
    if not g.symbols:
        g = index_workspace(workspace)
        g.save(workspace)
    hits = graph_find(g, name)
    if not hits:
        return f"No symbols matching '{name}'"
    lines = [f"Symbols matching '{name}':"]
    for sym in hits:
        lines.append(f"  {sym.kind} {sym.name} @ {sym.path}:{sym.line}")
    return "\n".join(lines)


def spawn_subagent(
    task: str,
    tools: str = "",
    mode: str = "single",
    *,
    runner: Any,
) -> str:
    tool_names = [t.strip() for t in tools.split(",") if t.strip()] if tools else None
    if mode == "orchestrated":
        return runner.run_orchestrated(task, tool_names)
    if mode == "parallel":
        subtasks = [t.strip() for t in task.split("||") if t.strip()]
        return runner.run_parallel_tasks(subtasks or [task], tool_names)
    return runner.run(task, tool_names)


def build_tool_registry(
    workspace: Path,
    *,
    include_subagent: bool = True,
    subagent_runner: Any | None = None,
    extra_tools: dict[str, ToolDefinition] | None = None,
    sandbox_config: Any | None = None,
    project_graph: Any | None = None,
    include_graph_tools: bool = True,
) -> dict[str, ToolDefinition]:
    """Build the tool registry bound to a workspace directory."""

    def bind(fn: Callable[..., str], category: str, schema: dict) -> ToolDefinition:
        return ToolDefinition(
            name=schema["name"],
            description=schema["description"],
            parameters=schema["parameters"],
            handler=lambda **kwargs: fn(**kwargs, workspace=workspace),
            category=category,
        )

    def bind_shell(fn: Callable[..., str], category: str, schema: dict) -> ToolDefinition:
        return ToolDefinition(
            name=schema["name"],
            description=schema["description"],
            parameters=schema["parameters"],
            handler=lambda **kwargs: fn(
                **kwargs, workspace=workspace, sandbox_config=sandbox_config
            ),
            category=category,
        )

    def bind_graph(fn: Callable[..., str], category: str, schema: dict) -> ToolDefinition:
        return ToolDefinition(
            name=schema["name"],
            description=schema["description"],
            parameters=schema["parameters"],
            handler=lambda **kwargs: fn(**kwargs, workspace=workspace, graph=project_graph),
            category=category,
        )

    def bind_runner(fn: Callable[..., str], category: str, schema: dict) -> ToolDefinition:
        return ToolDefinition(
            name=schema["name"],
            description=schema["description"],
            parameters=schema["parameters"],
            handler=lambda **kwargs: fn(**kwargs, runner=subagent_runner),
            category=category,
        )

    schemas = [
        {
            "name": "read_file",
            "description": "Read the contents of a file at the given path.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path to the file"},
                },
                "required": ["path"],
            },
            "fn": read_file,
            "category": "safe",
        },
        {
            "name": "write_file",
            "description": "Write content to a file, creating parent directories if needed.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path to the file"},
                    "content": {"type": "string", "description": "Full file content"},
                },
                "required": ["path", "content"],
            },
            "fn": write_file,
            "category": "mutating",
        },
        {
            "name": "edit_file",
            "description": (
                "Replace old_string with new_string in a file. "
                "old_string must appear exactly once."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path to the file"},
                    "old_string": {"type": "string", "description": "Exact text to find"},
                    "new_string": {"type": "string", "description": "Replacement text"},
                },
                "required": ["path", "old_string", "new_string"],
            },
            "fn": edit_file,
            "category": "mutating",
        },
        {
            "name": "list_dir",
            "description": "List files and directories at the given path.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Directory path"},
                },
                "required": ["path"],
            },
            "fn": list_dir,
            "category": "safe",
        },
        {
            "name": "grep",
            "description": "Recursively search for a regex pattern under a path.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Regex pattern"},
                    "path": {"type": "string", "description": "File or directory path"},
                },
                "required": ["pattern", "path"],
            },
            "fn": grep,
            "category": "safe",
        },
        {
            "name": "run_shell",
            "description": "Run a shell command in the workspace and return stdout/stderr.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Shell command to run"},
                },
                "required": ["command"],
            },
            "fn": run_shell,
            "category": "dangerous",
            "bind": "shell",
        },
        {
            "name": "find_symbol",
            "description": (
                "Search the project symbol index for functions/classes matching a name."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Symbol name or substring"},
                },
                "required": ["name"],
            },
            "fn": find_symbol,
            "category": "safe",
            "bind": "graph",
        },
        {
            "name": "related_files",
            "description": "List project files that import or depend on a given path.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Source file path"},
                },
                "required": ["path"],
            },
            "fn": related_files,
            "category": "safe",
            "bind": "graph",
        },
    ]

    if not include_graph_tools:
        schemas = [s for s in schemas if s.get("bind") != "graph"]

    registry: dict[str, ToolDefinition] = {}
    for s in schemas:
        bind_key = s.get("bind")
        if bind_key == "shell":
            bind_fn = bind_shell
        elif bind_key == "graph":
            bind_fn = bind_graph
        else:
            bind_fn = bind
        registry[s["name"]] = bind_fn(s["fn"], s["category"], s)

    if include_subagent and subagent_runner is not None:
        subagent_schema = {
            "name": "spawn_subagent",
            "description": (
                "Delegate a bounded sub-task to a read-only specialist subagent. "
                "Subagents cannot spawn further subagents."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "task": {"type": "string", "description": "Task description for the subagent"},
                    "tools": {
                        "type": "string",
                        "description": (
                            "Optional comma-separated tool names "
                            "(default: read_file,list_dir,grep)"
                        ),
                    },
                    "mode": {
                        "type": "string",
                        "enum": ["single", "orchestrated", "parallel"],
                        "description": (
                            "single=one subagent; orchestrated=worker+critic; "
                            "parallel=split task on ||"
                        ),
                    },
                },
                "required": ["task"],
            },
            "fn": spawn_subagent,
            "category": "dangerous",
        }
        registry["spawn_subagent"] = bind_runner(
            subagent_schema["fn"],
            subagent_schema["category"],
            subagent_schema,
        )

    if extra_tools:
        registry.update(extra_tools)

    return registry


def get_openai_tool_schemas(registry: dict[str, ToolDefinition]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        }
        for tool in registry.values()
    ]


def execute_tool(registry: dict[str, ToolDefinition], name: str, arguments: dict[str, Any]) -> str:
    if name not in registry:
        return f"Error: unknown tool '{name}'"
    tool = registry[name]
    try:
        return tool.handler(**arguments)
    except Exception as exc:
        return f"Error executing {name}: {exc}"
