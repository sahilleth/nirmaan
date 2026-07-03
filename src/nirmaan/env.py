"""Load environment variables from .env files (stdlib only)."""

from __future__ import annotations

import os
from pathlib import Path


def _parse_env_line(line: str) -> tuple[str, str] | None:
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    if line.startswith("export "):
        line = line[7:].strip()
    if "=" not in line:
        return None
    key, _, value = line.partition("=")
    key = key.strip()
    if not key:
        return None
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        value = value[1:-1]
    return key, value


def load_env_file(path: Path, *, override: bool = False) -> int:
    """Load KEY=VALUE pairs from a file. Returns count of vars set."""
    if not path.is_file():
        return 0
    loaded = 0
    for raw in path.read_text(encoding="utf-8").splitlines():
        parsed = _parse_env_line(raw)
        if not parsed:
            continue
        key, value = parsed
        if override or key not in os.environ:
            os.environ[key] = value
            loaded += 1
    return loaded


def load_env_files(workspace: Path) -> list[Path]:
    """Load .env files without overriding existing environment variables."""
    candidates = [
        workspace / ".nirmaan" / ".env",
        workspace / ".env",
    ]
    loaded_paths: list[Path] = []
    for path in candidates:
        if load_env_file(path):
            loaded_paths.append(path)
    return loaded_paths
