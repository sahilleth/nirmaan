"""Post-mutation verification — tests and linters after edits."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from nirmaan.config import VerificationConfig


@dataclass
class VerificationResult:
    passed: bool
    commands: list[str]
    output: str

    def summary(self) -> str:
        status = "PASS" if self.passed else "FAIL"
        return f"[verification {status}]\n{self.output}"


class VerificationRunner:
    def __init__(self, workspace: Path, config: VerificationConfig) -> None:
        self.workspace = workspace
        self.config = config

    def _run_commands(self, templates: list[str], path: str | None) -> VerificationResult:
        if not templates:
            return VerificationResult(passed=True, commands=[], output="(no checks configured)")
        outputs: list[str] = []
        commands_run: list[str] = []
        passed = True
        for template in templates:
            cmd = template.format(path=path or ".", workspace=str(self.workspace))
            commands_run.append(cmd)
            try:
                proc = subprocess.run(
                    cmd,
                    shell=True,
                    cwd=str(self.workspace),
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                passed = False
                outputs.append(f"$ {cmd}\nError: {exc}")
                continue
            block = f"$ {cmd}\nexit={proc.returncode}"
            if proc.stdout.strip():
                block += f"\nstdout:\n{proc.stdout.rstrip()}"
            if proc.stderr.strip():
                block += f"\nstderr:\n{proc.stderr.rstrip()}"
            outputs.append(block)
            if proc.returncode != 0:
                passed = False
        return VerificationResult(
            passed=passed,
            commands=commands_run,
            output="\n\n".join(outputs),
        )

    def after_tool(self, tool_name: str, args: dict, result: str) -> VerificationResult | None:
        if not self.config.enabled or not result or result.startswith("Error"):
            return None
        path = args.get("path")
        if tool_name == "edit_file" and isinstance(path, str):
            return self._run_commands(self.config.after_edit, path)
        if tool_name == "write_file" and isinstance(path, str):
            cmds = self.config.after_write or self.config.after_edit
            return self._run_commands(cmds, path)
        return None
