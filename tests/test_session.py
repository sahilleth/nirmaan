"""Tests for session persistence."""

from __future__ import annotations

import json

import pytest

from nirmaan.session import (
    create_session,
    list_sessions,
    load_session,
    save_session,
    validate_session_data,
)


def test_create_and_save_session(workspace):
    session = create_session("test-model", workspace)
    path = save_session(workspace, session)
    assert path.is_file()
    data = json.loads(path.read_text())
    assert data["metadata"]["model"] == "test-model"
    assert data["last_turn_status"] == "ok"


def test_load_session_partial_id(workspace):
    session = create_session("m", workspace)
    save_session(workspace, session)
    loaded = load_session(workspace, session.metadata.session_id[:8])
    assert loaded.metadata.session_id == session.metadata.session_id


def test_list_sessions_newest_first(workspace):
    s1 = create_session("a", workspace)
    save_session(workspace, s1)
    s2 = create_session("b", workspace)
    save_session(workspace, s2)
    items = list_sessions(workspace)
    assert len(items) >= 2
    assert items[0].session_id == s2.metadata.session_id


def test_validate_session_rejects_bad_role():
    with pytest.raises(ValueError, match="Invalid message role"):
        validate_session_data(
            {
                "metadata": {
                    "session_id": "x",
                    "created_at": "t",
                    "updated_at": "t",
                    "model": "m",
                    "workspace": "/tmp",
                },
                "messages": [{"role": "hacker", "content": "hi"}],
            }
        )


def test_failed_turn_status_persisted(workspace):
    session = create_session("m", workspace)
    session.last_turn_status = "error"
    session.last_turn_error = "API error"
    save_session(workspace, session)
    loaded = load_session(workspace, session.metadata.session_id)
    assert loaded.last_turn_status == "error"
    assert loaded.last_turn_error == "API error"


def test_active_skills_persisted(workspace):
    session = create_session("m", workspace)
    session.active_skills = ["review", "debug"]
    save_session(workspace, session)
    loaded = load_session(workspace, session.metadata.session_id)
    assert loaded.active_skills == ["review", "debug"]
