"""Tests for plugin skill discovery."""

from __future__ import annotations

from nirmaan.skills import SkillManager


def test_plugin_skills_discovered(workspace):
    plugin_dir = workspace / ".nirmaan" / "plugins" / "skills"
    plugin_dir.mkdir(parents=True)
    (plugin_dir / "extra.md").write_text(
        "---\nname: extra\ndescription: test\ntriggers: benchmark\n---\nDo extra things.\n",
        encoding="utf-8",
    )
    mgr = SkillManager(workspace)
    names = [s.name for s in mgr.list_skills()]
    assert "extra" in names
