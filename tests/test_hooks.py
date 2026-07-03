"""Tests for lifecycle hooks."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from nirmaan.hooks import HookRunner


def test_hook_runner_disabled_without_config(tmp_path: Path):
    runner = HookRunner.load(tmp_path)
    assert runner.enabled is False
    assert runner.pre_turn({"message": "hi"}).allow is True


def test_pre_tool_hook_blocks(tmp_path: Path):
    script = tmp_path / "block.sh"
    script.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)

    hooks_dir = tmp_path / ".nirmaan"
    hooks_dir.mkdir()
    (hooks_dir / "hooks.json").write_text(
        json.dumps({"pre_tool": [str(script)]}),
        encoding="utf-8",
    )

    runner = HookRunner.load(tmp_path)
    result = runner.pre_tool({"name": "run_shell", "arguments": {"command": "ls"}})
    assert result.allow is False


def test_post_turn_hook_runs(tmp_path: Path):
    out_file = tmp_path / "hook_ran.txt"
    script = tmp_path / "post.sh"
    script.write_text(f'#!/bin/sh\necho ok > "{out_file}"\n', encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)

    hooks_dir = tmp_path / ".nirmaan"
    hooks_dir.mkdir()
    (hooks_dir / "hooks.json").write_text(
        json.dumps({"post_turn": [str(script)]}),
        encoding="utf-8",
    )

    runner = HookRunner.load(tmp_path)
    runner.post_turn({"result": "done"})
    assert out_file.read_text(encoding="utf-8").strip() == "ok"
    assert os.environ.get("NIRMAAN_HOOK_PHASE") is None
