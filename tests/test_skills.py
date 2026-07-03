"""Tests for progressive skill loading."""

from __future__ import annotations

from pathlib import Path

from nirmaan.skills import SkillManager

SAMPLE_SKILL = """---
name: review
description: Code review guidance
triggers: review, audit
---

Always suggest tests and note security issues.
"""


def test_skill_manager_load_and_activate(tmp_path: Path):
    skills_dir = tmp_path / ".nirmaan" / "skills"
    skills_dir.mkdir(parents=True)
    (skills_dir / "review.md").write_text(SAMPLE_SKILL, encoding="utf-8")

    mgr = SkillManager(tmp_path)
    assert len(mgr.list_skills()) == 1
    assert mgr.activate("review")
    extra = mgr.system_extra()
    assert "Skill: review" in extra
    assert "security issues" in extra


def test_auto_activate_from_message(tmp_path: Path):
    skills_dir = tmp_path / ".nirmaan" / "skills"
    skills_dir.mkdir(parents=True)
    (skills_dir / "review.md").write_text(SAMPLE_SKILL, encoding="utf-8")

    mgr = SkillManager(tmp_path)
    activated = mgr.auto_activate_from_message("Please review this patch")
    assert activated == ["review"]
    assert "review" in mgr.active_names()
