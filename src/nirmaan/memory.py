"""Episodic memory — retrieval-augmented context beyond compaction."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass
class MemoryEntry:
    ts: str
    summary: str
    tags: list[str]

    def to_dict(self) -> dict:
        return {"ts": self.ts, "summary": self.summary, "tags": self.tags}


class EpisodicMemory:
    def __init__(self, workspace: Path, *, max_entries: int = 100) -> None:
        self.path = workspace / ".nirmaan" / "memory.jsonl"
        self.max_entries = max_entries
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, summary: str, *, tags: list[str] | None = None) -> None:
        entry = MemoryEntry(
            ts=datetime.now(timezone.utc).isoformat(),
            summary=summary.strip(),
            tags=tags or [],
        )
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry.to_dict()) + "\n")
        self._trim()

    def _trim(self) -> None:
        if not self.path.is_file():
            return
        lines = self.path.read_text(encoding="utf-8").splitlines()
        if len(lines) <= self.max_entries:
            return
        kept = lines[-self.max_entries :]
        self.path.write_text("\n".join(kept) + "\n", encoding="utf-8")

    def load_all(self) -> list[MemoryEntry]:
        if not self.path.is_file():
            return []
        entries: list[MemoryEntry] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
                entries.append(
                    MemoryEntry(
                        ts=str(raw.get("ts", "")),
                        summary=str(raw.get("summary", "")),
                        tags=[str(t) for t in raw.get("tags", [])],
                    )
                )
            except json.JSONDecodeError:
                continue
        return entries

    def retrieve(self, query: str, *, limit: int = 5) -> list[MemoryEntry]:
        terms = {t.lower() for t in query.split() if len(t) > 2}
        if not terms:
            return self.load_all()[-limit:]
        scored: list[tuple[int, MemoryEntry]] = []
        for entry in self.load_all():
            blob = (entry.summary + " " + " ".join(entry.tags)).lower()
            score = sum(1 for t in terms if t in blob)
            if score:
                scored.append((score, entry))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [e for _, e in scored[:limit]]

    def system_block(self, query: str) -> str:
        hits = self.retrieve(query)
        if not hits:
            return ""
        lines = ["[Episodic memory — relevant past context]"]
        for hit in hits:
            tag_str = f" ({', '.join(hit.tags)})" if hit.tags else ""
            lines.append(f"- {hit.summary}{tag_str}")
        return "\n".join(lines)
