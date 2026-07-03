"""Tests for structured observations."""

from __future__ import annotations

from nirmaan.observations import build_observation


def test_shell_observation_structured():
    obs = build_observation(
        "run_shell",
        {"command": "echo hi"},
        "exit_code=0\nstdout:\nhi",
    )
    assert obs.ok is True
    assert obs.structured["exit_code"] == 0
    assert "<observation" in obs.for_model()


def test_error_observation():
    obs = build_observation("read_file", {"path": "x"}, "Error: not found")
    assert obs.ok is False
