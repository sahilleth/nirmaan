"""Unified configuration from nirmaan.yaml with CLI overrides."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CONFIG_FILENAMES = ("nirmaan.yaml", "nirmaan.yml", ".nirmaan/nirmaan.yaml")


@dataclass
class FeatureFlags:
    compaction: bool = True
    sanitization: bool = True
    subagents: bool = True
    skills: bool = True
    hooks: bool = True
    mcp: bool = False
    verification: bool = True
    memory: bool = True
    telemetry: bool = False


@dataclass
class TelemetryConfig:
    enabled: bool = False
    service_name: str = "nirmaan"
    endpoint: str | None = None
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class VerificationConfig:
    enabled: bool = True
    after_edit: list[str] = field(default_factory=lambda: ["ruff check {path}"])
    after_write: list[str] = field(default_factory=list)


@dataclass
class AblationConfig:
    compaction: bool = True
    sanitization: bool = True
    subagents: bool = True
    skills: bool = True
    verification: bool = True
    memory: bool = True


@dataclass
class SandboxSettings:
    enabled: bool = True
    seccomp: bool = True
    block_network: bool = True
    allow_patterns: list[str] = field(default_factory=list)


@dataclass
class GraphSettings:
    enabled: bool = True
    auto_index: bool = True
    max_files: int = 500


@dataclass
class PolicyLearnSettings:
    enabled: bool = True
    use_learned: bool = True


@dataclass
class CacheSettings:
    enabled: bool = True
    prompt_cache_key: str | None = None
    stable_system: bool = True
    log_stats: bool = True
    cache_aware_compaction: bool = True


@dataclass
class NirmaanConfig:
    provider: str | None = None
    model: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    temperature: float | None = None
    max_context_tokens: int | None = None
    yolo: bool = False
    safe_only: bool = False
    features: FeatureFlags = field(default_factory=FeatureFlags)
    telemetry: TelemetryConfig = field(default_factory=TelemetryConfig)
    verification: VerificationConfig = field(default_factory=VerificationConfig)
    ablation: AblationConfig = field(default_factory=AblationConfig)
    hooks: dict[str, list[str]] = field(default_factory=dict)
    mcp_servers: dict[str, Any] = field(default_factory=dict)
    skill_names: list[str] = field(default_factory=list)
    memory_max_entries: int = 100
    subagent_max_parallel: int = 2
    subagent_roles: list[str] = field(default_factory=lambda: ["worker", "critic"])
    sandbox: SandboxSettings = field(default_factory=SandboxSettings)
    graph: GraphSettings = field(default_factory=GraphSettings)
    policy_learn: PolicyLearnSettings = field(default_factory=PolicyLearnSettings)
    cache: CacheSettings = field(default_factory=CacheSettings)
    raw: dict[str, Any] = field(default_factory=dict)


def _load_yaml_or_json(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix in {".yaml", ".yml"}:
        try:
            import yaml
        except ImportError as exc:
            raise ImportError(
                "PyYAML required for nirmaan.yaml — pip install pyyaml"
            ) from exc
        data = yaml.safe_load(text)
    else:
        data = json.loads(text)
    return data if isinstance(data, dict) else {}


def find_config_file(workspace: Path, explicit: Path | None = None) -> Path | None:
    if explicit and explicit.is_file():
        return explicit
    for name in CONFIG_FILENAMES:
        candidate = workspace / name
        if candidate.is_file():
            return candidate
    return None


def _merge_features(raw: dict[str, Any]) -> FeatureFlags:
    feats = raw.get("features", {})
    if not isinstance(feats, dict):
        feats = {}
    return FeatureFlags(
        compaction=bool(feats.get("compaction", True)),
        sanitization=bool(feats.get("sanitization", True)),
        subagents=bool(feats.get("subagents", True)),
        skills=bool(feats.get("skills", True)),
        hooks=bool(feats.get("hooks", True)),
        mcp=bool(feats.get("mcp", False)),
        verification=bool(feats.get("verification", True)),
        memory=bool(feats.get("memory", True)),
        telemetry=bool(feats.get("telemetry", False)),
    )


def load_config(workspace: Path, *, config_path: Path | None = None) -> NirmaanConfig:
    path = find_config_file(workspace, config_path)
    raw: dict[str, Any] = {}
    if path:
        raw = _load_yaml_or_json(path)

    llm = raw.get("llm", raw)
    if not isinstance(llm, dict):
        llm = raw

    tele_raw = raw.get("telemetry", {})
    if not isinstance(tele_raw, dict):
        tele_raw = {}

    ver_raw = raw.get("verification", {})
    if not isinstance(ver_raw, dict):
        ver_raw = {}

    abl_raw = raw.get("ablation", {})
    if not isinstance(abl_raw, dict):
        abl_raw = {}

    hooks_raw = raw.get("hooks", {})
    if not isinstance(hooks_raw, dict):
        hooks_raw = {}

    mcp_raw = raw.get("mcp", {}).get("servers", raw.get("mcp_servers", {}))
    if not isinstance(mcp_raw, dict):
        mcp_raw = {}

    mem_raw = raw.get("memory", {})
    if not isinstance(mem_raw, dict):
        mem_raw = {}

    sub_raw = raw.get("subagents", {})
    if not isinstance(sub_raw, dict):
        sub_raw = {}

    sb_raw = raw.get("sandbox", {})
    if not isinstance(sb_raw, dict):
        sb_raw = {}

    graph_raw = raw.get("graph", {})
    if not isinstance(graph_raw, dict):
        graph_raw = {}

    pol_raw = raw.get("policy_learn", {})
    if not isinstance(pol_raw, dict):
        pol_raw = {}

    cache_raw = raw.get("cache", {})
    if not isinstance(cache_raw, dict):
        cache_raw = {}

    skills_raw = raw.get("skills", {})
    active_skills: list[str] = []
    if isinstance(skills_raw, dict):
        val = skills_raw.get("active", [])
        if isinstance(val, list):
            active_skills = [str(v) for v in val]

    return NirmaanConfig(
        provider=llm.get("provider"),
        model=llm.get("model"),
        base_url=llm.get("base_url"),
        api_key=llm.get("api_key"),
        temperature=llm.get("temperature"),
        max_context_tokens=llm.get("max_context_tokens"),
        yolo=bool(raw.get("yolo", False)),
        safe_only=bool(raw.get("safe_only", False)),
        features=_merge_features(raw),
        telemetry=TelemetryConfig(
            enabled=bool(tele_raw.get("enabled", False)),
            service_name=str(tele_raw.get("service_name", "nirmaan")),
            endpoint=tele_raw.get("endpoint"),
            headers={
                str(k): str(v)
                for k, v in (tele_raw.get("headers") or {}).items()
                if isinstance(tele_raw.get("headers"), dict)
            },
        ),
        verification=VerificationConfig(
            enabled=bool(ver_raw.get("enabled", True)),
            after_edit=[str(c) for c in ver_raw.get("after_edit", ["ruff check {path}"])],
            after_write=[str(c) for c in ver_raw.get("after_write", [])],
        ),
        ablation=AblationConfig(
            compaction=bool(abl_raw.get("compaction", True)),
            sanitization=bool(abl_raw.get("sanitization", True)),
            subagents=bool(abl_raw.get("subagents", True)),
            skills=bool(abl_raw.get("skills", True)),
            verification=bool(abl_raw.get("verification", True)),
            memory=bool(abl_raw.get("memory", True)),
        ),
        hooks={str(k): list(v) for k, v in hooks_raw.items() if isinstance(v, list)},
        mcp_servers=mcp_raw,
        skill_names=active_skills,
        memory_max_entries=int(mem_raw.get("max_entries", 100)),
        subagent_max_parallel=int(sub_raw.get("max_parallel", 2)),
        subagent_roles=[str(r) for r in sub_raw.get("roles", ["worker", "critic"])],
        sandbox=SandboxSettings(
            enabled=bool(sb_raw.get("enabled", True)),
            seccomp=bool(sb_raw.get("seccomp", True)),
            block_network=bool(sb_raw.get("block_network", True)),
            allow_patterns=[str(p) for p in sb_raw.get("allow_patterns", [])],
        ),
        graph=GraphSettings(
            enabled=bool(graph_raw.get("enabled", True)),
            auto_index=bool(graph_raw.get("auto_index", True)),
            max_files=int(graph_raw.get("max_files", 500)),
        ),
        policy_learn=PolicyLearnSettings(
            enabled=bool(pol_raw.get("enabled", True)),
            use_learned=bool(pol_raw.get("use_learned", True)),
        ),
        cache=CacheSettings(
            enabled=bool(cache_raw.get("enabled", True)),
            prompt_cache_key=cache_raw.get("prompt_cache_key"),
            stable_system=bool(cache_raw.get("stable_system", True)),
            log_stats=bool(cache_raw.get("log_stats", True)),
            cache_aware_compaction=bool(cache_raw.get("cache_aware_compaction", True)),
        ),
        raw=raw,
    )


def apply_cli_overrides(cfg: NirmaanConfig, args: Any) -> NirmaanConfig:
    """Merge argparse namespace into config (CLI wins)."""
    if getattr(args, "provider", None):
        cfg.provider = args.provider
    if getattr(args, "model", None):
        cfg.model = args.model
    if getattr(args, "base_url", None):
        cfg.base_url = args.base_url
    if getattr(args, "api_key", None):
        cfg.api_key = args.api_key
    if getattr(args, "temperature", None) is not None:
        cfg.temperature = args.temperature
    if getattr(args, "max_context_tokens", None) is not None:
        cfg.max_context_tokens = args.max_context_tokens
    if getattr(args, "yolo", False):
        cfg.yolo = True
    if getattr(args, "safe_only", False):
        cfg.safe_only = True
    if getattr(args, "mcp", False):
        cfg.features.mcp = True
    if getattr(args, "no_compaction", False):
        cfg.features.compaction = False
        cfg.ablation.compaction = False
    if getattr(args, "no_sanitization", False):
        cfg.features.sanitization = False
        cfg.ablation.sanitization = False
    if getattr(args, "no_subagents", False):
        cfg.features.subagents = False
        cfg.ablation.subagents = False
    if getattr(args, "no_skills", False):
        cfg.features.skills = False
        cfg.ablation.skills = False
    if getattr(args, "no_verification", False):
        cfg.features.verification = False
        cfg.ablation.verification = False
    if getattr(args, "no_memory", False):
        cfg.features.memory = False
        cfg.ablation.memory = False
    if getattr(args, "telemetry", False):
        cfg.features.telemetry = True
        cfg.telemetry.enabled = True
    if getattr(args, "no_sandbox", False):
        cfg.sandbox.enabled = False
    if getattr(args, "no_graph", False):
        cfg.graph.enabled = False
        cfg.graph.auto_index = False
    if getattr(args, "no_policy_learn", False):
        cfg.policy_learn.enabled = False
        cfg.policy_learn.use_learned = False
    if getattr(args, "no_cache", False):
        cfg.cache.enabled = False
    return cfg
