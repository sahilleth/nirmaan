"""Expand @file mentions in user messages into inline file context."""

from __future__ import annotations

import re
from pathlib import Path

from nirmaan.tools import MAX_READ_BYTES, resolve_path

MENTION_PATTERN = re.compile(r'@("([^"]+)"|(\S+))')


def find_file_mentions(text: str) -> list[str]:
    return [m.group(2) or m.group(3) for m in MENTION_PATTERN.finditer(text)]


def expand_file_mentions(text: str, workspace: Path) -> str:
    """Replace @path mentions with the mention plus an attached file contents block."""

    def _replace(match: re.Match[str]) -> str:
        raw_path = match.group(2) or match.group(3)
        try:
            target = resolve_path(raw_path, workspace)
        except OSError as exc:
            return f"{match.group(0)}\n[Could not resolve {raw_path!r}: {exc}]"

        if not target.is_file():
            return f"{match.group(0)}\n[File not found: {target}]"

        data = target.read_bytes()
        if len(data) > MAX_READ_BYTES:
            return (
                f"{match.group(0)}\n"
                f"[File too large to attach: {target} ({len(data)} bytes)]"
            )

        content = data.decode("utf-8", errors="replace")
        rel = target.relative_to(workspace) if target.is_relative_to(workspace) else target
        return (
            f"{match.group(0)}\n\n"
            f"[Attached file: {rel}]\n"
            f"```\n{content}\n```"
        )

    return MENTION_PATTERN.sub(_replace, text)
