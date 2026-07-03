"""Live benchmark execution with real LLM agent runs."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from nirmaan.agent import Agent, AgentConfig
from nirmaan.bench import BenchReport, BenchResult
from nirmaan.bench_tasks import LIVE_SUITES
from nirmaan.config import NirmaanConfig, apply_cli_overrides, load_config
from nirmaan.context import ContextManager
from nirmaan.env import load_env_files
from nirmaan.events import EventLog
from nirmaan.llm import LLMClient, build_llm_config
from nirmaan.observations import build_observation
from nirmaan.sandbox import SandboxConfig
from nirmaan.sanitization import sanitize_tool_output
from nirmaan.tools import build_tool_registry


def list_live_suites() -> list[str]:
    return sorted(LIVE_SUITES.keys())


def _setup_task_workspace(base: Path, task: Any) -> Path:
    task_dir = base / task.id
    task_dir.mkdir(parents=True, exist_ok=True)
    for rel, content in task.workspace_files.items():
        target = task_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return task_dir


def _verify_task(task_dir: Path, task: Any) -> tuple[bool, str]:
    if task.verify_command:
        try:
            proc = subprocess.run(
                task.verify_command,
                shell=True,
                cwd=str(task_dir),
                capture_output=True,
                text=True,
                timeout=120,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, str(exc)
        ok = proc.returncode == 0
        output = (proc.stdout or "") + (proc.stderr or "")
        return ok, output.strip() or f"exit={proc.returncode}"
    return True, "no verify command"


def _build_bench_agent(
    workspace: Path,
    llm: LLMClient,
    app_config: NirmaanConfig,
    event_log: EventLog,
    *,
    verbose: bool,
) -> Agent:
    sandbox_config: SandboxConfig | None = None
    if app_config.sandbox.enabled:
        sandbox_config = SandboxConfig(
            enabled=True,
            seccomp=app_config.sandbox.seccomp,
            block_network=app_config.sandbox.block_network,
            allow_patterns=app_config.sandbox.allow_patterns,
        )
    registry = build_tool_registry(
        workspace,
        include_subagent=False,
        sandbox_config=sandbox_config,
    )
    context_mgr = ContextManager(llm, llm.config.model)
    agent = Agent(
        llm,
        registry,
        AgentConfig(
            model=llm.config.model,
            yolo=True,
            safe_only=False,
            temperature=app_config.temperature or 0.2,
            verbose=verbose,
        ),
        sanitize_tool_output=sanitize_tool_output,
        observation_builder=lambda n, a, r: build_observation(n, a, r).for_model(),
        on_tool_executed=context_mgr.on_tool_executed,
        event_log=event_log,
        quiet=True,
    )
    return agent


def run_suite_live(
    workspace: Path,
    suite_name: str,
    args: Any,
    *,
    mock_llm: Any | None = None,
) -> BenchReport:
    tasks = LIVE_SUITES.get(suite_name)
    if not tasks:
        raise ValueError(
            f"Unknown live suite: {suite_name}. Available: {', '.join(list_live_suites())}"
        )

    load_env_files(workspace)
    app_config = load_config(workspace, config_path=Path(args.config) if args.config else None)
    app_config = apply_cli_overrides(app_config, args)

    if mock_llm is None:
        llm = LLMClient(
            build_llm_config(
                app_config.provider or args.provider,
                model=app_config.model or args.model,
                api_key=app_config.api_key or args.api_key,
                base_url=app_config.base_url or args.base_url,
            )
        )
    else:
        llm = mock_llm

    abl = app_config.ablation
    report = BenchReport(
        suite=suite_name,
        ablation={
            "compaction": abl.compaction,
            "sanitization": abl.sanitization,
            "subagents": abl.subagents,
            "skills": abl.skills,
            "verification": abl.verification,
            "memory": abl.memory,
        },
    )

    with tempfile.TemporaryDirectory(prefix="nirmaan-bench-") as tmp:
        tmp_path = Path(tmp)
        for task in tasks:
            task_dir = _setup_task_workspace(tmp_path, task)
            event_log = EventLog(task_dir, f"bench-{task.id}")
            start = time.perf_counter()
            tool_calls = 0
            tokens = 0
            notes = ""

            agent = _build_bench_agent(
                task_dir,
                llm,
                app_config,
                event_log,
                verbose=bool(args.verbose or args.debug),
            )
            agent.add_user_message(task.prompt)
            event_log.emit("turn_start", message=task.prompt, bench_task=task.id)

            try:
                result = agent.run_turn()
                tool_calls = sum(1 for e in event_log.read_all() if e.get("kind") == "tool_call")
                tokens = agent.state.turn_usage.total_tokens
                notes = (result or "")[:200]
            except Exception as exc:
                notes = f"agent error: {exc}"
                report.results.append(
                    BenchResult(
                        suite=suite_name,
                        task_id=task.id,
                        success=False,
                        duration_ms=int((time.perf_counter() - start) * 1000),
                        tool_calls=tool_calls,
                        tokens=tokens,
                        notes=notes,
                    )
                )
                continue

            verified, verify_out = _verify_task(task_dir, task)
            tools_used = {
                e.get("data", {}).get("name")
                for e in event_log.read_all()
                if e.get("kind") == "tool_call"
            }
            expect_ok = (
                all(t in tools_used for t in task.expect_tools)
                if task.expect_tools
                else True
            )
            success = verified and expect_ok
            if not verified:
                notes += f" | verify failed: {verify_out[:150]}"
            elif not expect_ok:
                notes += f" | missing tools: {task.expect_tools}"
            else:
                notes += " | verify ok"

            duration_ms = int((time.perf_counter() - start) * 1000)
            event_log.emit("turn_end", result=result, success=success, tokens=tokens)
            report.results.append(
                BenchResult(
                    suite=suite_name,
                    task_id=task.id,
                    success=success,
                    duration_ms=duration_ms,
                    tool_calls=tool_calls,
                    tokens=tokens,
                    notes=notes,
                )
            )

            dest = workspace / ".nirmaan" / "bench_runs" / suite_name / task.id
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(task_dir, dest)

    return report
