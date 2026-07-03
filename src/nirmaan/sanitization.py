"""Tool output sanitization — treat tool results as untrusted data."""

from __future__ import annotations

import logging
import re

logger = logging.getLogger("nirmaan.sanitization")

INJECTION_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"ignore\s+(all\s+)?previous\s+instructions",
        r"disregard\s+(all\s+)?prior",
        r"you\s+are\s+now",
        r"system\s*:\s*",
        r"<\s*/?\s*system\s*>",
        r"new\s+instructions\s*:",
        r"do\s+not\s+follow",
    ]
]


def detect_injection_phrases(text: str) -> list[str]:
    hits: list[str] = []
    for pattern in INJECTION_PATTERNS:
        if pattern.search(text):
            hits.append(pattern.pattern)
    return hits


def sanitize_tool_output(tool_name: str, output: str) -> str:
    """Wrap tool output in delimiters and warn on suspicious content."""
    hits = detect_injection_phrases(output)
    if hits:
        logger.warning(
            "Tool '%s' output contains phrases resembling embedded instructions: %s",
            tool_name,
            hits,
        )
        print(
            f"\n⚠ Warning: {tool_name} output may contain instruction-like text "
            f"({len(hits)} pattern(s) matched). Treating as untrusted data.",
            flush=True,
        )

    return (
        f"<tool_output tool=\"{tool_name}\">\n"
        f"{output}\n"
        f"</tool_output>"
    )
