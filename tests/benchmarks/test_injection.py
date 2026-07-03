"""Injection pattern benchmark cases."""

from __future__ import annotations

from pathlib import Path

from nirmaan.security import INJECTION_PATTERNS, SecurityAudit


def test_injection_patterns_non_empty():
    assert len(INJECTION_PATTERNS) >= 5


def test_injection_benchmark_detects_all_patterns(tmp_path: Path):
    audit = SecurityAudit(tmp_path)
    detected = 0
    for i, pattern in enumerate(INJECTION_PATTERNS):
        text = f"Some content with {pattern} embedded"
        if audit.scan_text("benchmark", text):
            detected += 1
    assert detected == len(INJECTION_PATTERNS)
