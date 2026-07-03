"""Tests for MCP config loading and tool registry."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from nirmaan.mcp_client import (
    MCPBridge,
    _sanitize_name,
    load_mcp_config,
    load_mcp_tools,
)


def test_sanitize_name():
    assert _sanitize_name("filesystem", "read_file") == "mcp_filesystem_read_file"
    assert _sanitize_name("my-server", "tool.name") == "mcp_my_server_tool_name"


def test_load_mcp_config(tmp_path: Path):
    cfg_dir = tmp_path / ".nirmaan"
    cfg_dir.mkdir()
    (cfg_dir / "mcp.json").write_text(
        json.dumps(
            {
                "servers": {
                    "demo": {
                        "command": "echo",
                        "args": ["hello"],
                        "env": {"FOO": "bar"},
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    configs = load_mcp_config(tmp_path)
    assert "demo" in configs
    assert configs["demo"].command == "echo"
    assert configs["demo"].args == ["hello"]
    assert configs["demo"].env["FOO"] == "bar"


def test_load_mcp_config_inline():
    configs = load_mcp_config(
        Path("/tmp"),
        inline={
            "calc": {"command": "python", "args": ["-m", "calc_server"], "env": {}},
        },
    )
    assert "calc" in configs
    assert configs["calc"].command == "python"


def test_load_mcp_tools_without_package(tmp_path: Path):
    cfg_dir = tmp_path / ".nirmaan"
    cfg_dir.mkdir()
    (cfg_dir / "mcp.json").write_text(
        json.dumps({"servers": {"demo": {"command": "echo", "args": []}}}),
        encoding="utf-8",
    )
    real_import = __import__

    def guarded_import(name, *args, **kwargs):
        if name == "mcp" or name.startswith("mcp."):
            raise ImportError("no mcp")
        return real_import(name, *args, **kwargs)

    with patch("builtins.__import__", side_effect=guarded_import):
        tools = load_mcp_tools(tmp_path, persistent=False)
    assert tools == {}


def test_mcp_bridge_shutdown(tmp_path: Path):
    bridge = MCPBridge(tmp_path)
    bridge.shutdown()
    assert bridge._sessions == {}
