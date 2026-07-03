"""Tests for offline learned policy."""

from __future__ import annotations

import json

from nirmaan.policy import SessionPolicy
from nirmaan.policy_learn import PolicyModel, extract_features, train_policy


def _write_session_events(workspace, session_id: str, events: list[dict]) -> None:
    path = workspace / ".nirmaan" / "sessions" / session_id / "events.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")


def test_extract_features_counts_tool_calls():
    events = [
        {"kind": "tool_call", "data": {}},
        {"kind": "tool_result", "data": {"preview": "Error: x"}},
        {"kind": "turn_end", "data": {"tokens": 500}},
    ]
    feats = extract_features(events)
    assert feats[0] == 1.0
    assert feats[1] == 1.0


def test_train_policy_from_sessions(workspace):
    events = [{"kind": "turn_start", "data": {}} for _ in range(6)]
    events += [{"kind": "tool_call", "data": {}} for _ in range(12)]
    _write_session_events(workspace, "s1", events)
    model = train_policy(workspace)
    assert model.samples >= 1
    assert (workspace / ".nirmaan" / "policy_model.json").is_file()


def test_session_policy_uses_learned_model(workspace):
    events = [{"kind": "turn_start", "data": {}} for _ in range(8)]
    _write_session_events(workspace, "s2", events)
    train_policy(workspace)
    policy = SessionPolicy(
        workspace / ".nirmaan" / "sessions" / "s2" / "events.jsonl",
        workspace,
        use_learned=True,
    )
    hints = policy.hints()
    assert hints.notes
    assert any("learned" in n for n in hints.notes or [])


def test_policy_model_roundtrip():
    model = PolicyModel(
        weights_compact=[0.1, 0.2],
        weights_delegate=[0.0, 0.1],
        weights_caution=[-0.1, 0.0],
        bias_compact=0.5,
        feature_names=["a", "b"],
        samples=3,
    )
    data = model.to_dict()
    restored = PolicyModel.from_dict(data)
    assert restored.samples == 3
    assert restored.weights_compact == [0.1, 0.2]
