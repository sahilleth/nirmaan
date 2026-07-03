"""Shared pytest fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    return tmp_path.resolve()


@pytest.fixture
def registry(workspace: Path):
    from nirmaan.tools import build_tool_registry

    return build_tool_registry(workspace)
