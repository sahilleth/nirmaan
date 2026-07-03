"""Progressive skill loading from .nirmaan/skills/*.md and plugin skills."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

SKILLS_DIRS = (
    Path(".nirmaan/skills"),
    Path(".nirmaan/plugins/skills"),
)
FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)


@dataclass
class Skill:
    name: str
    description: str
    triggers: list[str]
    body: str
    path: Path


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    meta_raw = match.group(1)
    body = text[match.end() :]
    meta: dict[str, str] = {}
    for line in meta_raw.splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip()
    return meta, body


def _parse_triggers(raw: str) -> list[str]:
    if not raw:
        return []
    return [t.strip().lower() for t in raw.split(",") if t.strip()]


class SkillManager:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        self.skills_dirs = [workspace / d for d in SKILLS_DIRS]
        self.active: set[str] = set()
        self._skills: dict[str, Skill] = {}
        self.reload()

    def reload(self) -> None:
        self._skills.clear()
        for skills_dir in self.skills_dirs:
            if not skills_dir.is_dir():
                continue
            for path in sorted(skills_dir.glob("*.md")):
                text = path.read_text(encoding="utf-8")
                meta, body = _parse_frontmatter(text)
                name = meta.get("name", path.stem)
                if name in self._skills:
                    continue
                self._skills[name] = Skill(
                    name=name,
                    description=meta.get("description", ""),
                    triggers=_parse_triggers(meta.get("triggers", "")),
                    body=body.strip(),
                    path=path,
                )

    def list_skills(self) -> list[Skill]:
        return list(self._skills.values())

    def activate(self, name: str) -> bool:
        if name not in self._skills:
            return False
        self.active.add(name)
        return True

    def deactivate(self, name: str) -> None:
        self.active.discard(name)

    def clear(self) -> None:
        self.active.clear()

    def active_names(self) -> list[str]:
        return sorted(self.active)

    def auto_activate_from_message(self, message: str) -> list[str]:
        lowered = message.lower()
        activated: list[str] = []
        for skill in self._skills.values():
            if any(trigger in lowered for trigger in skill.triggers):
                if skill.name not in self.active:
                    self.active.add(skill.name)
                    activated.append(skill.name)
        return activated

    def system_extra(self) -> str:
        if not self.active:
            return ""
        blocks: list[str] = ["[Active skills — follow guidance below]"]
        for name in sorted(self.active):
            skill = self._skills[name]
            blocks.append(f"## Skill: {skill.name}\n{skill.body}")
        return "\n\n".join(blocks)

    def to_list(self) -> list[str]:
        return self.active_names()

    def load_from_list(self, names: list[str]) -> None:
        self.active = {n for n in names if n in self._skills}
