"""Seccomp and restricted execution for run_shell.

Linux: command allowlist + optional PR_SET_NO_NEW_PRIVS (not full seccomp BPF).
macOS: sandbox-exec profile with network denied when block_network=True.
"""

from __future__ import annotations

import os
import platform
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_SHELL_TIMEOUT = 120

BLOCKED_PATTERNS = (
    r"rm\s+-rf\s+/",
    r"mkfs\.",
    r"dd\s+if=",
    r">\s*/dev/sd",
    r"curl\s+.*\|\s*sh",
    r"wget\s+.*\|\s*sh",
    r"chmod\s+[0-7]*7[0-7]*7[0-7]*7",
)

ALLOWED_COMMAND_PREFIXES = (
    "pytest",
    "python",
    "python3",
    "ruff",
    "git ",
    "ls",
    "cat ",
    "echo ",
    "pwd",
    "find ",
    "grep ",
    "head ",
    "tail ",
    "wc ",
    "pip ",
    "uv ",
)


@dataclass
class SandboxConfig:
    enabled: bool = True
    seccomp: bool = True
    block_network: bool = True
    allow_patterns: list[str] = field(default_factory=list)


def _check_blocklist(command: str) -> str | None:
    for pattern in BLOCKED_PATTERNS:
        if re.search(pattern, command, re.IGNORECASE):
            return f"Blocked dangerous pattern: {pattern}"
    return None


def _check_allowlist(command: str, extra: list[str]) -> str | None:
    stripped = command.strip()
    allowed = list(ALLOWED_COMMAND_PREFIXES) + extra
    if any(stripped.startswith(p) for p in allowed):
        return None
    return (
        "Command not in sandbox allowlist. "
        f"Allowed prefixes: {', '.join(allowed[:8])}…"
    )


def _linux_seccomp_preexec() -> None:
    """Set no_new_privs on Linux (hardening helper, not a seccomp filter)."""
    try:
        import ctypes
        import ctypes.util

        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        prctl = libc.prctl
        prctl.argtypes = [
            ctypes.c_int,
            ctypes.c_ulong,
            ctypes.c_ulong,
            ctypes.c_ulong,
            ctypes.c_ulong,
        ]
        prctl.restype = ctypes.c_int
        PR_SET_NO_NEW_PRIVS = 38
        prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)
    except Exception:
        return


def _macos_sandbox_exec(
    command: str,
    workspace: Path,
    timeout: int,
) -> subprocess.CompletedProcess[str]:
    profile = f"""
(version 1)
(deny default)
(allow process-fork)
(allow process-exec)
(allow file-read*)
(allow file-write* (subpath "{str(workspace.resolve())}"))
(allow sysctl-read)
(allow signal (target self))
(allow mach-lookup)
(allow ipc-posix*)
(deny network*)
"""
    with tempfile.NamedTemporaryFile("w", suffix=".sb", delete=False) as fh:
        fh.write(profile)
        profile_path = fh.name
    try:
        return subprocess.run(
            ["sandbox-exec", "-f", profile_path, "/bin/sh", "-c", command],
            cwd=str(workspace),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    finally:
        os.unlink(profile_path)


def run_sandboxed_shell(
    command: str,
    *,
    workspace: Path,
    config: SandboxConfig,
    timeout: int = DEFAULT_SHELL_TIMEOUT,
) -> str:
    if not config.enabled:
        result = subprocess.run(
            command,
            shell=True,
            cwd=str(workspace),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return _format_result(result)

    blocked = _check_blocklist(command)
    if blocked:
        return f"Error: {blocked}"

    allow_err = _check_allowlist(command, config.allow_patterns)
    if allow_err:
        return f"Error: {allow_err}"

    preexec = None
    system = platform.system()
    if config.seccomp and config.block_network and system == "Linux":
        preexec = _linux_seccomp_preexec

    try:
        if system == "Darwin" and config.block_network:
            result = _macos_sandbox_exec(command, workspace, timeout)
        else:
            result = subprocess.run(
                command,
                shell=True,
                cwd=str(workspace),
                capture_output=True,
                text=True,
                timeout=timeout,
                preexec_fn=preexec,
            )
    except subprocess.TimeoutExpired:
        return "Error: command timed out"
    except OSError as exc:
        return f"Error executing command: {exc}"

    return _format_result(result)


def _format_result(result: subprocess.CompletedProcess[str]) -> str:
    parts = [f"exit_code={result.returncode}"]
    if result.stdout:
        parts.append(f"stdout:\n{result.stdout.rstrip()}")
    if result.stderr:
        parts.append(f"stderr:\n{result.stderr.rstrip()}")
    if result.returncode != 0 and "Killed" in (result.stderr or ""):
        parts.append("sandbox: process killed (seccomp/network block)")
    return "\n".join(parts)
