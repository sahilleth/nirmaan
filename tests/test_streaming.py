"""Tests for stream delta text extraction."""

from __future__ import annotations

from unittest.mock import MagicMock

from nirmaan.agent import stream_delta_text


def test_stream_delta_text_content_only():
    delta = MagicMock(content="hello", reasoning=None)
    assert stream_delta_text(delta) == "hello"


def test_stream_delta_text_reasoning_only():
    delta = MagicMock(content=None, reasoning="thinking...", reasoning_content=None)
    assert stream_delta_text(delta) == "thinking..."


def test_stream_delta_text_both():
    delta = MagicMock(content="answer", reasoning="think", reasoning_content=None)
    assert stream_delta_text(delta) == "answerthink"
