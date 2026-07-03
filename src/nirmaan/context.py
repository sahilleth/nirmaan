"""Context management — token estimation and boundary-aware compaction."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from nirmaan.constants import (
    DEFAULT_MAX_CONTEXT_TOKENS,
    PRESERVE_RECENT_TURNS,
    TOOL_CALLS_PER_BOUNDARY,
)
from nirmaan.llm import LLMClient, message_text

APPROX_CHARS_PER_TOKEN = 4


@dataclass
class CompactionState:
    original_user_request: str | None = None
    compacted: bool = False
    compaction_count: int = 0
    files_read: set[str] = field(default_factory=set)
    files_written: set[str] = field(default_factory=set)
    files_edited: set[str] = field(default_factory=set)
    commands_run: list[str] = field(default_factory=list)
    tool_calls_since_boundary: int = 0

    def touched_files_summary(self) -> str:
        lines: list[str] = []
        if self.files_read:
            lines.append("Files read: " + ", ".join(sorted(self.files_read)))
        if self.files_written:
            lines.append("Files written: " + ", ".join(sorted(self.files_written)))
        if self.files_edited:
            lines.append("Files edited: " + ", ".join(sorted(self.files_edited)))
        if self.commands_run:
            recent = self.commands_run[-10:]
            lines.append("Commands run: " + "; ".join(recent))
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            "original_user_request": self.original_user_request,
            "compacted": self.compacted,
            "count": self.compaction_count,
            "files_read": sorted(self.files_read),
            "files_written": sorted(self.files_written),
            "files_edited": sorted(self.files_edited),
            "commands_run": list(self.commands_run),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CompactionState:
        return cls(
            original_user_request=data.get("original_user_request"),
            compacted=bool(data.get("compacted", False)),
            compaction_count=int(data.get("count", 0)),
            files_read=set(data.get("files_read", [])),
            files_written=set(data.get("files_written", [])),
            files_edited=set(data.get("files_edited", [])),
            commands_run=list(data.get("commands_run", [])),
        )


@dataclass
class CompactionMeta:
    did_compact: bool = False
    before_tokens: int = 0
    after_tokens: int = 0
    cache_invalidated: bool = False
    stable_prefix_preserved: bool = False
    stable_prefix_messages: int = 0

    def to_event_data(self) -> dict[str, Any]:
        return {
            "before_tokens": self.before_tokens,
            "after_tokens": self.after_tokens,
            "cache_invalidated": self.cache_invalidated,
            "stable_prefix_preserved": self.stable_prefix_preserved,
            "stable_prefix_messages": self.stable_prefix_messages,
        }


def estimate_tokens(messages: list[dict[str, Any]]) -> int:
    total_chars = 0
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, str):
            total_chars += len(content)
        elif content is None and msg.get("tool_calls"):
            total_chars += len(json.dumps(msg["tool_calls"]))
    return max(1, total_chars // APPROX_CHARS_PER_TOKEN)


def is_subgoal_boundary(tool_name: str, result: str) -> bool:
    """Detect natural compaction boundaries after successful subgoal work."""
    if result.startswith("Error"):
        return False
    if tool_name in {"write_file", "edit_file"}:
        return True
    if tool_name == "run_shell" and "exit_code=0" in result:
        return True
    return False


def track_tool_execution(
    state: CompactionState,
    tool_name: str,
    args: dict[str, Any],
    result: str,
) -> None:
    """Record touched files/commands for compaction summaries."""
    state.tool_calls_since_boundary += 1
    if result.startswith("Error"):
        return

    path = args.get("path")
    if tool_name == "read_file" and isinstance(path, str):
        state.files_read.add(path)
    elif tool_name == "write_file" and isinstance(path, str):
        state.files_written.add(path)
    elif tool_name == "edit_file" and isinstance(path, str):
        state.files_edited.add(path)
    elif tool_name == "run_shell":
        command = args.get("command")
        if isinstance(command, str) and command.strip():
            state.commands_run.append(command.strip())
            if len(state.commands_run) > 50:
                state.commands_run = state.commands_run[-50:]


def _summarize_messages(
    llm: LLMClient,
    model: str,
    messages: list[dict[str, Any]],
    *,
    touched_files: str = "",
) -> str:
    payload = json.dumps(messages, indent=2, default=str)
    if len(payload) > 40_000:
        payload = payload[:40_000] + "\n… (truncated)"

    context_note = ""
    if touched_files:
        context_note = f"Touched files/commands during this segment:\n{touched_files}\n\n"

    return llm.complete(
        model=model,
        messages=[
            {
                "role": "system",
                "content": (
                    "Summarize the following agent conversation segment concisely. "
                    "Preserve: files touched (read/written/edited), commands run, "
                    "key decisions, errors, and outcomes. "
                    "Do NOT include or repeat safety/system instructions. "
                    "Output plain text only."
                ),
            },
            {"role": "user", "content": context_note + payload},
        ],
        temperature=0.2,
    ) or "(empty summary)"


def stream_delta_text_from_message(message: Any) -> str:
    return message_text(message)


def _turn_groups(messages: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Split messages into turn groups starting at each user message."""
    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for msg in messages:
        if msg.get("role") == "user" and current:
            groups.append(current)
            current = [msg]
        else:
            current.append(msg)
    if current:
        groups.append(current)
    return groups


def maybe_compact(
    llm: LLMClient,
    model: str,
    messages: list[dict[str, Any]],
    state: CompactionState,
    *,
    max_context_tokens: int,
    force_boundary: bool = False,
    ignore_threshold: bool = False,
    cache_aware: bool = True,
    cache_enabled: bool = True,
) -> tuple[list[dict[str, Any]], CompactionMeta]:
    """Compact old tool-heavy history when over threshold at a boundary."""
    meta = CompactionMeta(before_tokens=estimate_tokens(messages))
    tokens = meta.before_tokens
    if tokens < max_context_tokens and not ignore_threshold:
        meta.after_tokens = tokens
        return messages, meta

    if not force_boundary and not ignore_threshold:
        meta.after_tokens = tokens
        return messages, meta

    groups = _turn_groups(messages)
    if len(groups) <= PRESERVE_RECENT_TURNS + 1:
        meta.after_tokens = tokens
        return messages, meta

    preserve_recent = groups[-PRESERVE_RECENT_TURNS:]
    to_summarize = groups[: -PRESERVE_RECENT_TURNS]

    if not to_summarize:
        meta.after_tokens = tokens
        return messages, meta

    flat_to_summarize = [m for g in to_summarize for m in g]
    touched = state.touched_files_summary()
    summary = _summarize_messages(llm, model, flat_to_summarize, touched_files=touched)

    if state.original_user_request is None:
        for msg in messages:
            if msg.get("role") == "user":
                state.original_user_request = msg.get("content", "")
                break

    from nirmaan.cache import (
        compaction_cache_invalidated,
        first_user_message_index,
        stable_prefix_message_count,
    )

    first_user_idx = first_user_message_index(messages)
    first_user_msg = messages[first_user_idx] if first_user_idx is not None else None
    stable_prefix_messages = stable_prefix_message_count(messages)

    compacted: list[dict[str, Any]] = []
    stable_prefix_preserved = False
    if cache_aware and first_user_msg is not None:
        compacted.append(dict(first_user_msg))
        stable_prefix_preserved = True
    elif state.original_user_request:
        compacted.append(
            {
                "role": "user",
                "content": f"[Original request — preserved]\n{state.original_user_request}",
            }
        )
    elif first_user_msg is not None:
        compacted.append(dict(first_user_msg))

    summary_body = (
        f"[Compacted history summary #{state.compaction_count + 1}]\n{summary}\n\n"
        f"(Safety instructions remain in the system prompt. "
        f"Approx tokens before compaction: {tokens})"
    )
    if touched:
        summary_body += f"\n\n[Touched files/commands — preserved]\n{touched}"

    compacted.append({"role": "assistant", "content": summary_body})
    for group in preserve_recent:
        compacted.extend(group)

    state.compacted = True
    state.compaction_count += 1
    state.tool_calls_since_boundary = 0
    print(
        f"\n[compact] Summarized {len(to_summarize)} turn group(s); "
        f"kept last {PRESERVE_RECENT_TURNS} verbatim.",
        flush=True,
    )
    if stable_prefix_preserved:
        print("[compact] Stable prefix preserved for provider cache.", flush=True)

    meta.did_compact = True
    meta.after_tokens = estimate_tokens(compacted)
    meta.stable_prefix_preserved = stable_prefix_preserved
    meta.stable_prefix_messages = stable_prefix_messages if stable_prefix_preserved else 0
    meta.cache_invalidated = compaction_cache_invalidated(
        cache_enabled=cache_enabled,
        stable_prefix_preserved=stable_prefix_preserved,
    )
    return compacted, meta


class ContextManager:
    def __init__(
        self,
        llm: LLMClient,
        model: str,
        *,
        max_context_tokens: int = DEFAULT_MAX_CONTEXT_TOKENS,
        cache_aware_compaction: bool = True,
        cache_enabled: bool = True,
    ) -> None:
        self.llm = llm
        self.model = model
        self.max_context_tokens = max_context_tokens
        self.cache_aware_compaction = cache_aware_compaction
        self.cache_enabled = cache_enabled
        self.state = CompactionState()
        self._pending_boundary = False
        self.last_compaction: CompactionMeta | None = None

    def load_state(self, data: dict[str, Any]) -> None:
        self.state = CompactionState.from_dict(data)

    def state_dict(self) -> dict[str, Any]:
        return self.state.to_dict()

    def on_user_message(self, content: str) -> None:
        """Fresh user instruction is always a compaction boundary."""
        if self.state.original_user_request is None:
            self.state.original_user_request = content
        self._pending_boundary = True

    def on_tool_executed(self, tool_name: str, args: dict[str, Any], result: str) -> None:
        track_tool_execution(self.state, tool_name, args, result)
        if is_subgoal_boundary(tool_name, result):
            self._pending_boundary = True
        elif self.state.tool_calls_since_boundary >= TOOL_CALLS_PER_BOUNDARY:
            self._pending_boundary = True

    def maybe_compact_messages(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        tokens = estimate_tokens(messages)
        if tokens < self.max_context_tokens:
            self.last_compaction = None
            return messages

        if not self._pending_boundary:
            self.last_compaction = None
            return messages

        updated, meta = maybe_compact(
            self.llm,
            self.model,
            messages,
            self.state,
            max_context_tokens=self.max_context_tokens,
            force_boundary=True,
            cache_aware=self.cache_aware_compaction,
            cache_enabled=self.cache_enabled,
        )
        if meta.did_compact:
            self._pending_boundary = False
            self.last_compaction = meta
        else:
            self.last_compaction = None
        return updated

    def token_count(self, messages: list[dict[str, Any]]) -> int:
        return estimate_tokens(messages)

    def force_compact_messages(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Force compaction regardless of token threshold (/compact)."""
        groups = _turn_groups(messages)
        if len(groups) <= PRESERVE_RECENT_TURNS + 1:
            print(
                f"[compact] Need more than {PRESERVE_RECENT_TURNS + 1} turn groups "
                f"(have {len(groups)}).",
                flush=True,
            )
            self.last_compaction = None
            return messages
        updated, meta = maybe_compact(
            self.llm,
            self.model,
            messages,
            self.state,
            max_context_tokens=self.max_context_tokens,
            force_boundary=True,
            ignore_threshold=True,
            cache_aware=self.cache_aware_compaction,
            cache_enabled=self.cache_enabled,
        )
        if meta.did_compact:
            self._pending_boundary = False
            self.last_compaction = meta
        else:
            self.last_compaction = None
        return updated

    def policy_triggered_compact(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Compact when policy hints suggest it (ignores token threshold)."""
        groups = _turn_groups(messages)
        if len(groups) <= PRESERVE_RECENT_TURNS + 1:
            self.last_compaction = None
            return messages
        updated, meta = maybe_compact(
            self.llm,
            self.model,
            messages,
            self.state,
            max_context_tokens=self.max_context_tokens,
            force_boundary=True,
            ignore_threshold=True,
            cache_aware=self.cache_aware_compaction,
            cache_enabled=self.cache_enabled,
        )
        if meta.did_compact:
            self._pending_boundary = False
            self.last_compaction = meta
        else:
            self.last_compaction = None
        return updated
