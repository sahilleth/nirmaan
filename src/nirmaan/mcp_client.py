"""MCP integration — persistent server sessions and tool registry."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nirmaan.tools import ToolDefinition

logger = logging.getLogger("nirmaan.mcp")

MCP_CONFIG = Path(".nirmaan/mcp.json")


def _sanitize_name(server: str, tool: str) -> str:
    raw = f"mcp_{server}_{tool}"
    return re.sub(r"[^a-zA-Z0-9_]", "_", raw)[:64]


@dataclass
class MCPServerConfig:
    command: str
    args: list[str]
    env: dict[str, str]


def load_mcp_config(
    workspace: Path,
    inline: dict[str, Any] | None = None,
) -> dict[str, MCPServerConfig]:
    if inline:
        servers = inline
    else:
        path = workspace / MCP_CONFIG
        if not path.is_file():
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Invalid mcp.json: %s", exc)
            return {}
        servers = raw.get("servers", raw)
    if not isinstance(servers, dict):
        return {}
    out: dict[str, MCPServerConfig] = {}
    for name, cfg in servers.items():
        if not isinstance(cfg, dict):
            continue
        cmd = cfg.get("command")
        if not cmd:
            continue
        args = cfg.get("args", [])
        env = cfg.get("env", {})
        out[str(name)] = MCPServerConfig(
            command=str(cmd),
            args=[str(a) for a in args] if isinstance(args, list) else [],
            env={str(k): str(v) for k, v in env.items()} if isinstance(env, dict) else {},
        )
    return out


class MCPBridge:
    """Keep MCP stdio sessions alive for the nirmaan process lifetime."""

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._sessions: dict[str, Any] = {}
        self._contexts: list[Any] = []
        self._tool_map: dict[str, tuple[str, str]] = {}

    def _ensure_loop(self) -> asyncio.AbstractEventLoop:
        if self._loop and self._loop.is_running():
            return self._loop
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._thread.start()
        return self._loop

    async def _connect_server(
        self,
        server_name: str,
        cfg: MCPServerConfig,
    ) -> list[tuple[str, str, dict[str, Any]]]:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        params = StdioServerParameters(
            command=cfg.command,
            args=cfg.args,
            env={**os.environ, **cfg.env},
            cwd=str(self.workspace),
        )
        read_write = stdio_client(params)
        read, write = await read_write.__aenter__()
        self._contexts.append(read_write)
        session_ctx = ClientSession(read, write)
        session = await session_ctx.__aenter__()
        self._contexts.append(session_ctx)
        await session.initialize()
        self._sessions[server_name] = session
        discovered: list[tuple[str, str, dict[str, Any]]] = []
        tools_result = await session.list_tools()
        for tool in tools_result.tools:
            schema = tool.inputSchema if hasattr(tool, "inputSchema") else {}
            if not isinstance(schema, dict):
                schema = {"type": "object", "properties": {}}
            discovered.append((tool.name, tool.description or tool.name, schema))
        return discovered

    async def _call_tool_async(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> str:
        session = self._sessions.get(server_name)
        if session is None:
            return f"Error: MCP server '{server_name}' not connected"
        result = await session.call_tool(tool_name, arguments)
        parts = []
        for block in result.content:
            text = getattr(block, "text", None)
            if text:
                parts.append(text)
        return "\n".join(parts) if parts else str(result.content)

    def start(self, configs: dict[str, MCPServerConfig]) -> dict[str, ToolDefinition]:
        try:
            import mcp  # noqa: F401
        except ImportError:
            logger.info("MCP not installed; pip install nirmaan[mcp]")
            return {}

        loop = self._ensure_loop()
        registry: dict[str, ToolDefinition] = {}
        for server_name, cfg in configs.items():
            try:
                future = asyncio.run_coroutine_threadsafe(
                    self._connect_server(server_name, cfg),
                    loop,
                )
                discovered = future.result(timeout=120)
            except Exception as exc:
                logger.warning("MCP server %s failed: %s", server_name, exc)
                continue
            for mcp_tool_name, description, schema in discovered:
                nirmaan_name = _sanitize_name(server_name, mcp_tool_name)
                self._tool_map[nirmaan_name] = (server_name, mcp_tool_name)

                def handler(
                    _server=server_name,
                    _tool=mcp_tool_name,
                    **kwargs: Any,
                ) -> str:
                    try:
                        fut = asyncio.run_coroutine_threadsafe(
                            self._call_tool_async(_server, _tool, kwargs),
                            loop,
                        )
                        return fut.result(timeout=120)
                    except Exception as exc:
                        return f"Error executing MCP tool {_tool}: {exc}"

                registry[nirmaan_name] = ToolDefinition(
                    name=nirmaan_name,
                    description=f"[MCP:{server_name}] {description}",
                    parameters=schema,
                    handler=handler,
                    category="safe",
                )
        return registry

    def shutdown(self) -> None:
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        self._sessions.clear()


def load_mcp_tools(
    workspace: Path,
    *,
    persistent: bool = True,
    inline_servers: dict[str, Any] | None = None,
    bridge: MCPBridge | None = None,
) -> dict[str, ToolDefinition]:
    configs = load_mcp_config(workspace, inline_servers)
    if not configs:
        return {}
    if persistent:
        if bridge is None:
            bridge = MCPBridge(workspace)
        return bridge.start(configs)
    return _load_ephemeral(configs, workspace)


def _load_ephemeral(
    configs: dict[str, MCPServerConfig],
    workspace: Path,
) -> dict[str, ToolDefinition]:
    """Fallback: one connection per tool call (slow)."""
    try:
        import mcp  # noqa: F401
    except ImportError:
        return {}

    async def _discover(server_name: str, cfg: MCPServerConfig):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        params = StdioServerParameters(
            command=cfg.command, args=cfg.args, env={**os.environ, **cfg.env}, cwd=str(workspace)
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await session.list_tools()

    registry: dict[str, ToolDefinition] = {}
    for server_name, cfg in configs.items():
        try:
            tools_result = asyncio.run(_discover(server_name, cfg))
        except Exception as exc:
            logger.warning("MCP discovery failed for %s: %s", server_name, exc)
            continue
        for tool in tools_result.tools:
            schema = tool.inputSchema if hasattr(tool, "inputSchema") else {}
            if not isinstance(schema, dict):
                schema = {"type": "object", "properties": {}}

            async def _call(cfg=cfg, tool_name=tool.name, **kwargs):
                from mcp import ClientSession, StdioServerParameters
                from mcp.client.stdio import stdio_client

                params = StdioServerParameters(
                    command=cfg.command,
                    args=cfg.args,
                    env={**os.environ, **cfg.env},
                    cwd=str(workspace),
                )
                async with stdio_client(params) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        result = await session.call_tool(tool_name, kwargs)
                        parts = [
                            getattr(b, "text", "")
                            for b in result.content
                            if getattr(b, "text", None)
                        ]
                        return "\n".join(parts)

            def make_handler(call_fn, tool_name):
                def handler(**kwargs):
                    try:
                        return asyncio.run(call_fn(**kwargs))
                    except Exception as exc:
                        return f"Error executing MCP tool {tool_name}: {exc}"

                return handler

            nirmaan_name = _sanitize_name(server_name, tool.name)
            registry[nirmaan_name] = ToolDefinition(
                name=nirmaan_name,
                description=f"[MCP:{server_name}] {tool.description or tool.name}",
                parameters=schema,
                handler=make_handler(_call, tool.name),
                category="safe",
            )
    return registry
