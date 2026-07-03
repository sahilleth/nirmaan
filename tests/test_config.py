"""Tests for nirmaan.yaml configuration."""

from __future__ import annotations

from pathlib import Path

from nirmaan.config import apply_cli_overrides, load_config


def test_load_config_missing_returns_defaults(tmp_path: Path):
    cfg = load_config(tmp_path)
    assert cfg.features.compaction is True
    assert cfg.ablation.sanitization is True


def test_load_yaml_config(tmp_path: Path):
    (tmp_path / "nirmaan.yaml").write_text(
        """
features:
  compaction: false
llm:
  provider: vllm
  model: test-model
""",
        encoding="utf-8",
    )
    cfg = load_config(tmp_path)
    assert cfg.features.compaction is False
    assert cfg.provider == "vllm"
    assert cfg.model == "test-model"


def test_apply_cli_ablation_flags(tmp_path: Path):
    class Args:
        no_compaction = True
        no_sanitization = True
        no_subagents = False
        no_skills = False
        no_verification = False
        no_memory = False
        telemetry = False
        mcp = False
        yolo = False
        safe_only = False
        provider = "groq"
        model = None
        base_url = None
        api_key = None
        temperature = 0.3
        max_context_tokens = 12000

    cfg = apply_cli_overrides(load_config(tmp_path), Args())
    assert cfg.features.compaction is False
    assert cfg.ablation.compaction is False
