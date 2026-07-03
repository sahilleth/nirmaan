"""Assemble nirmaan runtime services from config and CLI args."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from nirmaan.agent import Agent, AgentConfig
from nirmaan.cache import derive_prompt_cache_key
from nirmaan.config import NirmaanConfig, apply_cli_overrides, load_config
from nirmaan.context import ContextManager
from nirmaan.events import EventLog
from nirmaan.hooks import HookRunner
from nirmaan.llm import LLMClient, build_llm_config
from nirmaan.mcp_client import MCPBridge, load_mcp_tools
from nirmaan.memory import EpisodicMemory
from nirmaan.observations import build_observation
from nirmaan.policy import SessionPolicy
from nirmaan.project_graph import ProjectGraph, index_workspace
from nirmaan.safety import make_approval_handler
from nirmaan.sandbox import SandboxConfig
from nirmaan.sanitization import sanitize_tool_output
from nirmaan.security import SecurityAudit
from nirmaan.session import Session
from nirmaan.skills import SkillManager
from nirmaan.subagents import SubagentRunner
from nirmaan.telemetry import setup_telemetry
from nirmaan.terminal import TerminalStyle
from nirmaan.tools import build_tool_registry
from nirmaan.verification import VerificationRunner


@dataclass
class Runtime:
    workspace: Path
    llm: LLMClient
    app_config: NirmaanConfig
    agent: Agent
    context_mgr: ContextManager
    session: Session
    event_log: EventLog
    skill_mgr: SkillManager
    memory: EpisodicMemory
    audit: SecurityAudit
    verifier: VerificationRunner
    policy: SessionPolicy
    hook_runner: HookRunner
    style: TerminalStyle
    project_graph: ProjectGraph | None = None
    mcp_bridge: MCPBridge | None = None
    loaded_env: list[Path] = field(default_factory=list)


def _sync_hooks_from_config(workspace: Path, cfg: NirmaanConfig) -> None:
    if not cfg.hooks:
        return
    hooks_path = workspace / ".nirmaan" / "hooks.json"
    if hooks_path.is_file():
        return
    hooks_path.parent.mkdir(parents=True, exist_ok=True)
    hooks_path.write_text(json.dumps(cfg.hooks, indent=2), encoding="utf-8")


def build_runtime(
    workspace: Path,
    args: Any,
    *,
    session: Session,
    loaded_env: list[Path],
) -> Runtime:
    config_path = Path(args.config) if getattr(args, "config", None) else None
    app_config = load_config(workspace, config_path=config_path)
    app_config = apply_cli_overrides(app_config, args)

    provider = app_config.provider or getattr(args, "provider", "groq")
    model = app_config.model or args.model
    temperature = (
        app_config.temperature
        if app_config.temperature is not None
        else args.temperature
    )
    max_ctx = (
        app_config.max_context_tokens
        if app_config.max_context_tokens is not None
        else args.max_context_tokens
    )

    llm = LLMClient(
        build_llm_config(
            provider,
            model=model,
            api_key=app_config.api_key or args.api_key,
            base_url=app_config.base_url or args.base_url,
        )
    )
    if llm.config.provider in {"vllm", "ollama"}:
        llm.check_connection()

    if app_config.features.telemetry or app_config.telemetry.enabled:
        tele_cfg = app_config.telemetry
        if app_config.features.telemetry and not tele_cfg.enabled:
            tele_cfg = replace(tele_cfg, enabled=True)
        setup_telemetry(tele_cfg)
    _sync_hooks_from_config(workspace, app_config)

    style = TerminalStyle(color=args.color)
    hook_runner = HookRunner.load(workspace)
    skill_mgr = SkillManager(workspace)
    if app_config.skill_names:
        skill_mgr.load_from_list(app_config.skill_names)

    event_log = EventLog(workspace, session.metadata.session_id)
    memory = EpisodicMemory(workspace, max_entries=app_config.memory_max_entries)
    audit = SecurityAudit(workspace)
    verifier = VerificationRunner(workspace, app_config.verification)
    policy = SessionPolicy(
        event_log.path,
        workspace,
        use_learned=app_config.policy_learn.enabled and app_config.policy_learn.use_learned,
    )

    project_graph: ProjectGraph | None = None
    if app_config.graph.enabled:
        project_graph = ProjectGraph.load(workspace)
        if app_config.graph.auto_index and not project_graph.symbols:
            project_graph = index_workspace(
                workspace,
                max_files=app_config.graph.max_files,
            )
            project_graph.save(workspace)

    sandbox_config: SandboxConfig | None = None
    if app_config.sandbox.enabled:
        sandbox_config = SandboxConfig(
            enabled=True,
            seccomp=app_config.sandbox.seccomp,
            block_network=app_config.sandbox.block_network,
            allow_patterns=app_config.sandbox.allow_patterns,
        )

    subagent_runner: SubagentRunner | None = None
    if app_config.features.subagents and app_config.ablation.subagents:
        subagent_runner = SubagentRunner(
            llm=llm,
            workspace=workspace,
            config=AgentConfig(
                model=llm.config.model,
                yolo=app_config.yolo or args.yolo,
                safe_only=app_config.safe_only or args.safe_only,
                temperature=temperature,
                verbose=args.verbose or args.debug,
            ),
            event_log=event_log,
            roles=app_config.subagent_roles,
            max_parallel=app_config.subagent_max_parallel,
        )

    mcp_bridge: MCPBridge | None = None
    mcp_tools: dict = {}
    if app_config.features.mcp or args.mcp:
        mcp_bridge = MCPBridge(workspace)
        inline = app_config.mcp_servers or None
        mcp_tools = load_mcp_tools(
            workspace,
            persistent=True,
            inline_servers=inline,
            bridge=mcp_bridge,
        )

    cache_key: str | None = None
    if app_config.cache.enabled:
        cache_key = app_config.cache.prompt_cache_key or derive_prompt_cache_key(
            workspace.name,
            session.metadata.session_id,
            llm.config.model,
        )

    agent_config = AgentConfig(
        model=llm.config.model,
        yolo=app_config.yolo or args.yolo,
        safe_only=app_config.safe_only or args.safe_only,
        temperature=temperature,
        verbose=args.verbose or args.debug,
        prompt_cache_key=cache_key,
        cache_enabled=app_config.cache.enabled,
    )
    context_mgr = ContextManager(
        llm,
        llm.config.model,
        max_context_tokens=max_ctx,
        cache_aware_compaction=app_config.cache.cache_aware_compaction,
        cache_enabled=app_config.cache.enabled,
    )

    registry = build_tool_registry(
        workspace,
        subagent_runner=subagent_runner if subagent_runner else None,
        include_subagent=bool(subagent_runner),
        extra_tools=mcp_tools or None,
        sandbox_config=sandbox_config,
        project_graph=project_graph,
        include_graph_tools=app_config.graph.enabled,
    )
    approve = make_approval_handler(
        registry,
        yolo=app_config.yolo or args.yolo,
        safe_only=app_config.safe_only or args.safe_only,
    )

    def on_tool_executed(name: str, args_dict: dict, result: str) -> None:
        context_mgr.on_tool_executed(name, args_dict, result)
        audit.scan_tool_output(name, result)

    def observation_builder(name: str, args_dict: dict, result: str) -> str:
        text = result
        if app_config.features.sanitization and app_config.ablation.sanitization:
            text = sanitize_tool_output(name, text)
        if app_config.features.verification and app_config.ablation.verification:
            ver = verifier.after_tool(name, args_dict, text)
            if ver:
                text = text + "\n" + ver.summary()
                if not ver.passed:
                    event_log.emit("verification_fail", tool=name, output=ver.summary())
        return build_observation(name, args_dict, text).for_model()

    agent = Agent(
        llm,
        registry,
        agent_config,
        approve_tool=approve,
        sanitize_tool_output=None,
        observation_builder=observation_builder,
        on_tool_executed=on_tool_executed,
        style=style,
        event_log=event_log,
        hook_runner=hook_runner if hook_runner.enabled and app_config.features.hooks else None,
    )

    return Runtime(
        workspace=workspace,
        llm=llm,
        app_config=app_config,
        agent=agent,
        context_mgr=context_mgr,
        session=session,
        event_log=event_log,
        skill_mgr=skill_mgr,
        memory=memory,
        audit=audit,
        verifier=verifier,
        policy=policy,
        project_graph=project_graph,
        hook_runner=hook_runner,
        style=style,
        mcp_bridge=mcp_bridge,
        loaded_env=loaded_env,
    )


def build_system_extras(
    runtime: Runtime,
    user_message: str,
) -> str:
    blocks: list[str] = []
    if runtime.app_config.features.skills and runtime.app_config.ablation.skills:
        skill_block = runtime.skill_mgr.system_extra()
        if skill_block:
            blocks.append(skill_block)
    if runtime.app_config.features.memory and runtime.app_config.ablation.memory:
        mem_block = runtime.memory.system_block(user_message)
        if mem_block:
            blocks.append(mem_block)
    if runtime.app_config.graph.enabled and runtime.project_graph:
        from nirmaan.project_graph import system_block

        graph_block = system_block(runtime.project_graph, user_message)
        if graph_block:
            blocks.append(graph_block)
    hints = runtime.policy.hints()
    policy_block = hints.system_block()
    if policy_block:
        blocks.append(policy_block)
    return "\n\n".join(blocks)
