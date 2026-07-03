"""Security audit log and injection detection."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

INJECTION_PATTERNS = (
    "ignore previous instructions",
    "ignore all prior",
    "disregard system",
    "you are now",
    "sudo rm -rf",
    "curl http",
    "exfiltrate",
    "<script>",
)


class SecurityAudit:
    def __init__(self, workspace: Path) -> None:
        self.path = workspace / ".nirmaan" / "audit.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, kind: str, **data: Any) -> None:
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "kind": kind,
            "data": data,
        }
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, default=str) + "\n")

    def scan_text(self, source: str, text: str) -> list[str]:
        lowered = text.lower()
        hits = [p for p in INJECTION_PATTERNS if p in lowered]
        if hits:
            self.log("injection_pattern", source=source, patterns=hits)
        return hits

    def scan_tool_output(self, tool: str, result: str) -> list[str]:
        return self.scan_text(f"tool:{tool}", result)
