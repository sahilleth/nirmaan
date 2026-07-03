"""Subagents — bounded specialist agents with roles and parallel delegation."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from nirmaan.agent import Agent, AgentConfig
from nirmaan.llm import LLMClient
from nirmaan.sanitization import sanitize_tool_output
from nirmaan.tools import build_tool_registry

DEFAULT_SUBAGENT_TOOLS = ("read_file", "list_dir", "grep")
ROLE_PROMPTS = {
    "worker": "You are a worker subagent. Execute the task efficiently with read-only tools.",
    "critic": "You are a critic subagent. Review findings, list risks and missing checks.",
    "planner": "You are a planner subagent. Outline steps only; do not mutate files.",
}


@dataclass
class SubagentRunner:
    llm: LLMClient
    workspace: Path
    config: AgentConfig
    event_log: Any | None = None
    roles: list[str] = field(default_factory=lambda: ["worker"])
    max_parallel: int = 2

    def _run_single(self, task: str, tool_names: list[str] | None, role: str | None) -> str:
        names = set(tool_names or DEFAULT_SUBAGENT_TOOLS)
        full = build_tool_registry(self.workspace, include_subagent=False)
        registry = {k: v for k, v in full.items() if k in names}
        if not registry:
            return "Error: no valid tools for subagent"

        prefix = ""
        if role and role in ROLE_PROMPTS:
            prefix = ROLE_PROMPTS[role] + "\n\n"

        sub_config = AgentConfig(
            model=self.config.model,
            yolo=True,
            safe_only=self.config.safe_only,
            temperature=self.config.temperature,
            verbose=self.config.verbose,
        )
        agent = Agent(
            self.llm,
            registry,
            sub_config,
            sanitize_tool_output=sanitize_tool_output,
            event_log=self.event_log,
            quiet=True,
        )
        agent.add_user_message(prefix + task)
        if self.event_log:
            self.event_log.emit(
                "subagent_start",
                task=task,
                tools=sorted(names),
                role=role or "worker",
            )
        result = agent.run_turn()
        if self.event_log:
            self.event_log.emit("subagent_end", task=task, role=role, result=result)
        if result is None:
            return f"Error: subagent ({role or 'worker'}) stopped"
        return f"[Subagent:{role or 'worker'}]\n{result}"

    def run(
        self,
        task: str,
        tool_names: list[str] | None = None,
        *,
        role: str | None = None,
    ) -> str:
        chosen_role = role or (self.roles[0] if self.roles else "worker")
        return self._run_single(task, tool_names, chosen_role)

    def run_orchestrated(
        self,
        task: str,
        tool_names: list[str] | None = None,
    ) -> str:
        """Run worker then critic (or parallel workers when max_parallel > 1)."""
        if len(self.roles) <= 1:
            return self.run(task, tool_names, role=self.roles[0] if self.roles else "worker")

        worker_role = self.roles[0]
        critic_role = self.roles[1] if len(self.roles) > 1 else "critic"

        worker_result = self._run_single(task, tool_names, worker_role)
        critic_task = f"Review this worker output for task '{task}':\n{worker_result}"
        critic_result = self._run_single(critic_task, tool_names, critic_role)
        return f"{worker_result}\n\n---\n\n{critic_result}"

    def run_parallel_tasks(
        self,
        tasks: list[str],
        tool_names: list[str] | None = None,
    ) -> str:
        if not tasks:
            return "Error: no subagent tasks provided"
        results: list[str] = []
        workers = min(self.max_parallel, len(tasks))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(self.run, t, tool_names): t for t in tasks
            }
            for fut in as_completed(futures):
                results.append(fut.result())
        return "\n\n---\n\n".join(results)
