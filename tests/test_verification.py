"""Tests for post-edit verification."""

from __future__ import annotations

from nirmaan.config import VerificationConfig
from nirmaan.verification import VerificationRunner


def test_verification_skips_on_error_result(workspace):
    runner = VerificationRunner(workspace, VerificationConfig(enabled=True))
    assert runner.after_tool("edit_file", {"path": "x.py"}, "Error: fail") is None


def test_verification_runs_after_edit(workspace):
    runner = VerificationRunner(
        workspace,
        VerificationConfig(enabled=True, after_edit=["echo ok {path}"]),
    )
    result = runner.after_tool("edit_file", {"path": "sample.py"}, "Edited sample.py")
    assert result is not None
    assert result.passed is True
    assert "ok sample.py" in result.output
