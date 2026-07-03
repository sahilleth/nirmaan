"""Tests for closed-loop policy actions."""

from __future__ import annotations

from unittest.mock import MagicMock

from nirmaan.policy import PolicyHints, apply_policy_before_turn


def test_policy_require_approval_disables_yolo():
    agent = MagicMock()
    agent.config.yolo = True
    agent.state.messages = []
    context_mgr = MagicMock()
    context_mgr.token_count.return_value = 100
    context_mgr.policy_triggered_compact.return_value = []
    event_log = MagicMock()

    hints = PolicyHints(suggest_approve_caution=True)
    actions = apply_policy_before_turn(
        hints,
        agent=agent,
        context_mgr=context_mgr,
        event_log=event_log,
        compaction_enabled=True,
    )
    assert actions.require_approval is True
    assert agent.config.yolo is False
    event_log.emit.assert_called_with("policy_action", action="require_approval")
