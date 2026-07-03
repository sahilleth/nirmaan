"""Offline policy hints from session event logs."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class PolicyHints:
    suggest_compact: bool = False
    suggest_delegate: bool = False
    suggest_approve_caution: bool = False
    tool_error_rate: float = 0.0
    compaction_count: int = 0
    notes: list[str] | None = None

    def system_block(self) -> str:
        if not any([self.suggest_compact, self.suggest_delegate, self.suggest_approve_caution]):
            return ""
        lines = ["[Policy hints from session history]"]
        if self.suggest_compact:
            lines.append("- Context is growing; prefer focused reads before large edits.")
        if self.suggest_delegate:
            lines.append("- Consider spawn_subagent for isolated read-only exploration.")
        if self.suggest_approve_caution:
            lines.append("- Recent tool failures elevated; double-check mutating actions.")
        if self.notes:
            lines.extend(f"- {n}" for n in self.notes)
        return "\n".join(lines)


def load_events(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    events: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return events


def analyze_events(events: list[dict[str, Any]]) -> PolicyHints:
    if not events:
        return PolicyHints()

    kinds = Counter(e.get("kind") for e in events)
    tool_calls = kinds.get("tool_call", 0)
    tool_errors = sum(
        1
        for e in events
        if e.get("kind") == "tool_result"
        and str(e.get("data", {}).get("preview", "")).startswith("Error")
    )
    compact_count = kinds.get("compact", 0)
    error_rate = (tool_errors / tool_calls) if tool_calls else 0.0

    recent_turns = sum(1 for e in events[-50:] if e.get("kind") == "turn_start")

    return PolicyHints(
        suggest_compact=recent_turns >= 6 or compact_count >= 2,
        suggest_delegate=tool_calls >= 12 and compact_count == 0,
        suggest_approve_caution=error_rate >= 0.25,
        tool_error_rate=error_rate,
        compaction_count=compact_count,
        notes=[f"events={len(events)} tool_calls={tool_calls}"],
    )


@dataclass
class PolicyActions:
    did_compact: bool = False
    require_approval: bool = False
    delegate_suggested: bool = False


def apply_policy_before_turn(
    hints: PolicyHints,
    *,
    agent: Any,
    context_mgr: Any,
    event_log: Any,
    compaction_enabled: bool,
    cache_enabled: bool = True,
) -> PolicyActions:
    """Closed-loop policy: act on hints, not just inject text."""
    actions = PolicyActions(
        require_approval=hints.suggest_approve_caution,
        delegate_suggested=hints.suggest_delegate,
    )
    if hints.suggest_compact and compaction_enabled:
        updated = context_mgr.policy_triggered_compact(agent.state.messages)
        if context_mgr.last_compaction and context_mgr.last_compaction.did_compact:
            agent.state.messages = updated
            event_log.emit(
                "compact",
                policy_triggered=True,
                **context_mgr.last_compaction.to_event_data(),
            )
            actions.did_compact = True
    if actions.require_approval and getattr(agent.config, "yolo", False):
        agent.config.yolo = False
        event_log.emit("policy_action", action="require_approval")
    return actions


class SessionPolicy:
    def __init__(
        self,
        event_log_path: Path,
        workspace: Path | None = None,
        *,
        use_learned: bool = True,
    ) -> None:
        self.event_log_path = event_log_path
        self.workspace = workspace
        self.use_learned = use_learned

    def hints(self) -> PolicyHints:
        events = load_events(self.event_log_path)
        if self.workspace and self.use_learned:
            from nirmaan.policy_learn import PolicyModel, predict_hints

            model = PolicyModel.load(self.workspace)
            if model and model.samples > 0:
                return predict_hints(model, events)
        return analyze_events(events)
