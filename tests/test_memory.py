"""Tests for episodic memory."""

from __future__ import annotations

from pathlib import Path

from nirmaan.memory import EpisodicMemory


def test_memory_append_and_retrieve(tmp_path: Path):
    mem = EpisodicMemory(tmp_path, max_entries=10)
    mem.append("Fixed compaction boundary detection", tags=["compaction"])
    mem.append("Added spawn_subagent tool", tags=["subagent"])
    hits = mem.retrieve("compaction boundary")
    assert hits
    assert "compaction" in hits[0].summary.lower()
