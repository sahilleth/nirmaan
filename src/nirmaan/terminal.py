"""Terminal styling helpers for REPL output."""

from __future__ import annotations

import os
import sys


def should_use_color(color_flag: bool | None) -> bool:
    if color_flag is False:
        return False
    if color_flag is True:
        return True
    return sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


class TerminalStyle:
    def __init__(self, *, color: bool | None = None) -> None:
        self._on = should_use_color(color)

    def _wrap(self, code: str, text: str) -> str:
        if not self._on:
            return text
        return f"\033[{code}m{text}\033[0m"

    def agent_label(self) -> str:
        return self._wrap("1;36", "nirmaan")

    def tool(self, text: str) -> str:
        return self._wrap("36", text)

    def tool_result(self, text: str) -> str:
        return self._wrap("32", text)

    def error(self, text: str) -> str:
        return self._wrap("31", text)

    def meta(self, text: str) -> str:
        return self._wrap("90", text)

    def warn(self, text: str) -> str:
        return self._wrap("33", text)
