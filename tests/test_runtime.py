"""Tests for runtime wiring."""

from __future__ import annotations

import argparse

from nirmaan.runtime import build_runtime, build_system_extras
from nirmaan.session import create_session


def test_build_runtime_wires_services(workspace):
    args = argparse.Namespace(
        config=None,
        workspace=str(workspace),
        provider="groq",
        model="test-model",
        api_key="test-key",
        base_url=None,
        temperature=0.3,
        max_context_tokens=8000,
        yolo=True,
        safe_only=False,
        verbose=False,
        debug=False,
        mcp=False,
        telemetry=False,
        no_compaction=False,
        no_sanitization=False,
        no_subagents=False,
        no_skills=False,
        no_verification=False,
        no_memory=False,
        no_sandbox=False,
        no_graph=False,
        no_policy_learn=False,
        color=False,
    )
    session = create_session("test-model", workspace)
    runtime = build_runtime(workspace, args, session=session, loaded_env=[])
    assert runtime.agent is not None
    assert runtime.policy is not None
    assert "read_file" in runtime.agent.registry
    extras = build_system_extras(runtime, "find Agent class")
    assert isinstance(extras, str)


def test_no_graph_disables_graph_tools(workspace):
    args = argparse.Namespace(
        config=None,
        workspace=str(workspace),
        provider="groq",
        model="test-model",
        api_key="test-key",
        base_url=None,
        temperature=0.3,
        max_context_tokens=8000,
        yolo=True,
        safe_only=False,
        verbose=False,
        debug=False,
        mcp=False,
        telemetry=False,
        no_compaction=False,
        no_sanitization=False,
        no_subagents=False,
        no_skills=False,
        no_verification=False,
        no_memory=False,
        no_sandbox=False,
        no_graph=True,
        no_policy_learn=False,
        color=False,
    )
    session = create_session("test-model", workspace)
    runtime = build_runtime(workspace, args, session=session, loaded_env=[])
    assert "find_symbol" not in runtime.agent.registry
