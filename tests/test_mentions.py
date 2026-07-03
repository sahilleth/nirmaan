"""Tests for @file mention expansion."""

from __future__ import annotations

from nirmaan.mentions import expand_file_mentions, find_file_mentions


def test_find_file_mentions():
    assert find_file_mentions("Review @src/main.py please") == ["src/main.py"]
    assert find_file_mentions('Check @"my file.py"') == ["my file.py"]


def test_expand_file_mentions_inlines_content(workspace):
    target = workspace / "sample.py"
    target.write_text("print('hi')", encoding="utf-8")
    expanded = expand_file_mentions("Explain @sample.py", workspace)
    assert "[Attached file: sample.py]" in expanded
    assert "print('hi')" in expanded


def test_expand_missing_file(workspace):
    expanded = expand_file_mentions("Look at @missing.py", workspace)
    assert "[File not found:" in expanded
