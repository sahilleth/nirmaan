"""Lifecycle hooks — external scripts observe agent and tool events."""

from __future__ import annotations

import json
import logging
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger("nirmaan.hooks")

HOOKS_FILENAME = "hooks.json"
DEFAULT_HOOKS = {
    "pre_turn": [],
    "post_turn": [],
    "pre_tool": [],
    "post_tool": [],
}


@dataclass
class HookResult:
    allow: bool = True
    message: str = ""


@dataclass
class HookRunner:
    workspace: Path
    hooks: dict[str, list[str]] = field(default_factory=lambda: dict(DEFAULT_HOOKS))
    enabled: bool = True

    @classmethod
    def load(cls, workspace: Path) -> HookRunner:
        path = workspace / ".nirmaan" / HOOKS_FILENAME
        if not path.is_file():
            return cls(workspace=workspace, enabled=False)
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Invalid hooks.json: %s", exc)
            return cls(workspace=workspace, enabled=False)
        hooks = dict(DEFAULT_HOOKS)
        for key in hooks:
            val = raw.get(key, [])
            if isinstance(val, list):
                hooks[key] = [str(v) for v in val]
        return cls(workspace=workspace, hooks=hooks, enabled=True)

    def _run_scripts(self, phase: str, payload: dict[str, Any]) -> HookResult:
        scripts = self.hooks.get(phase, [])
        if not self.enabled or not scripts:
            return HookResult()

        for script in scripts:
            cmd = script if Path(script).is_absolute() else str(self.workspace / script)
            env = os.environ.copy()
            env["NIRMAAN_HOOK_PHASE"] = phase
            env["NIRMAAN_WORKSPACE"] = str(self.workspace)
            try:
                proc = subprocess.run(
                    [cmd],
                    input=json.dumps(payload),
                    text=True,
                    capture_output=True,
                    cwd=str(self.workspace),
                    env=env,
                    timeout=30,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                logger.warning("Hook %s failed: %s", cmd, exc)
                if phase == "pre_tool":
                    return HookResult(allow=False, message=f"Hook error: {exc}")
                continue

            if proc.stdout.strip():
                logger.info("Hook %s stdout: %s", cmd, proc.stdout.strip()[:200])
            if proc.returncode != 0:
                msg = proc.stderr.strip() or f"exit {proc.returncode}"
                logger.warning("Hook %s blocked (%s): %s", phase, cmd, msg)
                if phase in {"pre_tool", "pre_turn"}:
                    return HookResult(allow=False, message=msg)
        return HookResult()

    def pre_turn(self, payload: dict[str, Any]) -> HookResult:
        return self._run_scripts("pre_turn", payload)

    def post_turn(self, payload: dict[str, Any]) -> HookResult:
        self._run_scripts("post_turn", payload)
        return HookResult()

    def pre_tool(self, payload: dict[str, Any]) -> HookResult:
        return self._run_scripts("pre_tool", payload)

    def post_tool(self, payload: dict[str, Any]) -> HookResult:
        self._run_scripts("post_tool", payload)
        return HookResult()
