"""Session persistence — save and resume conversation history."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SESSIONS_DIR = Path(".nirmaan/sessions")
ALLOWED_ROLES = {"user", "assistant", "tool", "system"}


@dataclass
class SessionMetadata:
    session_id: str
    created_at: str
    updated_at: str
    model: str
    workspace: str
    message_count: int = 0


@dataclass
class Session:
    metadata: SessionMetadata
    messages: list[dict[str, Any]] = field(default_factory=list)
    compaction: dict[str, Any] = field(default_factory=dict)
    token_usage: dict[str, int] = field(default_factory=dict)
    last_turn_status: str = "ok"  # "ok" | "error"
    last_turn_error: str | None = None
    active_skills: list[str] = field(default_factory=list)


def _sessions_dir(workspace: Path) -> Path:
    d = workspace / SESSIONS_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def _validate_message(msg: Any) -> dict[str, Any]:
    if not isinstance(msg, dict):
        raise ValueError("Each message must be an object")
    role = msg.get("role")
    if role not in ALLOWED_ROLES:
        raise ValueError(f"Invalid message role: {role!r}")
    if role == "tool" and not msg.get("tool_call_id"):
        raise ValueError("Tool messages must include tool_call_id")
    if role == "assistant" and msg.get("tool_calls") is not None:
        if not isinstance(msg["tool_calls"], list):
            raise ValueError("assistant.tool_calls must be a list")
    return msg


def validate_session_data(data: Any) -> Session:
    """Validate loaded session JSON — treat files as untrusted."""
    if not isinstance(data, dict):
        raise ValueError("Session file must be a JSON object")

    meta_raw = data.get("metadata")
    if not isinstance(meta_raw, dict):
        raise ValueError("Missing or invalid metadata")

    required = {"session_id", "created_at", "updated_at", "model", "workspace"}
    missing = required - set(meta_raw.keys())
    if missing:
        raise ValueError(f"Metadata missing fields: {sorted(missing)}")

    messages_raw = data.get("messages")
    if not isinstance(messages_raw, list):
        raise ValueError("messages must be a list")

    messages = [_validate_message(m) for m in messages_raw]

    metadata = SessionMetadata(
        session_id=str(meta_raw["session_id"]),
        created_at=str(meta_raw["created_at"]),
        updated_at=str(meta_raw["updated_at"]),
        model=str(meta_raw["model"]),
        workspace=str(meta_raw["workspace"]),
        message_count=len(messages),
    )

    compaction = data.get("compaction", {})
    if not isinstance(compaction, dict):
        compaction = {}

    token_usage = data.get("token_usage", {})
    if not isinstance(token_usage, dict):
        token_usage = {}

    last_turn_status = data.get("last_turn_status", "ok")
    if last_turn_status not in {"ok", "error"}:
        last_turn_status = "ok"
    last_turn_error = data.get("last_turn_error")
    if last_turn_error is not None and not isinstance(last_turn_error, str):
        last_turn_error = str(last_turn_error)

    active_skills_raw = data.get("active_skills", [])
    active_skills: list[str] = []
    if isinstance(active_skills_raw, list):
        active_skills = [str(s) for s in active_skills_raw]

    return Session(
        metadata=metadata,
        messages=messages,
        compaction=compaction,
        token_usage=token_usage,
        last_turn_status=last_turn_status,
        last_turn_error=last_turn_error,
        active_skills=active_skills,
    )


def create_session(model: str, workspace: Path) -> Session:
    now = datetime.now(timezone.utc).isoformat()
    session_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
    return Session(
        metadata=SessionMetadata(
            session_id=session_id,
            created_at=now,
            updated_at=now,
            model=model,
            workspace=str(workspace),
            message_count=0,
        ),
    )


def save_session(workspace: Path, session: Session) -> Path:
    session.metadata.updated_at = datetime.now(timezone.utc).isoformat()
    session.metadata.message_count = len(session.messages)
    path = _sessions_dir(workspace) / f"{session.metadata.session_id}.json"
    payload = {
        "metadata": asdict(session.metadata),
        "messages": session.messages,
        "compaction": session.compaction,
        "token_usage": session.token_usage,
        "last_turn_status": session.last_turn_status,
        "last_turn_error": session.last_turn_error,
        "active_skills": session.active_skills,
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def load_session(workspace: Path, session_id: str) -> Session:
    path = _sessions_dir(workspace) / f"{session_id}.json"
    if not path.is_file():
        # Allow partial id match
        candidates = sorted(_sessions_dir(workspace).glob(f"*{session_id}*.json"))
        if len(candidates) == 1:
            path = candidates[0]
        elif len(candidates) > 1:
            raise FileNotFoundError(
                f"Multiple sessions match '{session_id}': "
                + ", ".join(p.stem for p in candidates)
            )
        else:
            raise FileNotFoundError(f"Session not found: {session_id}")

    raw = json.loads(path.read_text(encoding="utf-8"))
    session = validate_session_data(raw)
    return session


@dataclass
class SessionSummary:
    session_id: str
    created_at: str
    updated_at: str
    model: str
    message_count: int
    last_turn_status: str
    path: Path


def list_sessions(workspace: Path, *, limit: int = 20) -> list[SessionSummary]:
    """List saved sessions, newest first."""
    directory = _sessions_dir(workspace)
    paths = sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    summaries: list[SessionSummary] = []
    for path in paths[:limit]:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            session = validate_session_data(raw)
        except (json.JSONDecodeError, ValueError, OSError):
            continue
        summaries.append(
            SessionSummary(
                session_id=session.metadata.session_id,
                created_at=session.metadata.created_at,
                updated_at=session.metadata.updated_at,
                model=session.metadata.model,
                message_count=session.metadata.message_count,
                last_turn_status=session.last_turn_status,
                path=path,
            )
        )
    return summaries
