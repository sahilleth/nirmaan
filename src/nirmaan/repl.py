"""REPL slash-command handling — never forwarded to the LLM."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from nirmaan.agent import Agent
    from nirmaan.context import ContextManager
    from nirmaan.session import Session
    from nirmaan.skills import SkillManager
    from nirmaan.terminal import TerminalStyle

HELP_TEXT = """Slash commands (handled locally — never sent to the model):
  /help              Show this help
  /exit, /quit       Exit nirmaan
  /clear             Clear conversation history (keeps session file)
  /session           Show current session id and stats
  /sessions          List recent saved sessions
  /compact           Force context compaction now
  /model [name]      Show or change the model for subsequent turns
  /skill list        List available skills
  /skill load NAME   Activate a skill for subsequent turns
  /skill unload NAME Deactivate a skill

Attach files inline with @path in any message, e.g.:
  Explain @src/nirmaan/agent.py
  Review @"path/with spaces/file.py"
"""

KNOWN_SLASH_COMMANDS = frozenset({
    "/help",
    "/?",
    "/exit",
    "/quit",
    "/clear",
    "/session",
    "/sessions",
    "/compact",
    "/model",
    "/skill",
})


def is_slash_command(line: str) -> bool:
    """True if input is a REPL slash command (must not be sent to the LLM)."""
    stripped = line.strip()
    if not stripped:
        return False
    return stripped.startswith("/")


def parse_slash_command(line: str) -> tuple[str, str]:
    parts = line.strip().split(maxsplit=1)
    cmd = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""
    return cmd, arg


def handle_slash_command(
    line: str,
    *,
    agent: Agent,
    context_mgr: ContextManager,
    session: Session,
    workspace: Path,
    style: TerminalStyle,
    print_sessions: Callable[[Path], None],
    save_session_state: Callable[[], None],
    skill_mgr: SkillManager | None = None,
) -> bool:
    """Execute a slash command. Returns True if the REPL should exit."""
    cmd, arg = parse_slash_command(line)

    if cmd in {"/help", "/?"}:
        print(HELP_TEXT)
        return False

    if cmd in {"/exit", "/quit"}:
        return True

    if cmd == "/clear":
        from nirmaan.context import CompactionState

        agent.state.messages = []
        agent.state.loop_signature = None
        agent.state.loop_repeat_count = 0
        context_mgr.state = CompactionState()
        session.last_turn_status = "ok"
        session.last_turn_error = None
        save_session_state()
        print("[cleared] Conversation history reset.\n")
        return False

    if cmd == "/session":
        tokens = context_mgr.token_count(agent.state.messages)
        print(f"Session id:     {session.metadata.session_id}")
        print(f"Model:          {agent.config.model}")
        print(f"Temperature:    {agent.config.temperature}")
        print(f"Messages:       {len(agent.state.messages)}")
        print(f"Tokens (approx): {tokens}")
        print(f"Max context:    {context_mgr.max_context_tokens}")
        touched = context_mgr.state.touched_files_summary()
        if touched:
            print(f"Touched files:\n{touched}")
        print(f"Last turn:      {session.last_turn_status}")
        if session.last_turn_error:
            print(f"Last error:     {session.last_turn_error}")
        if skill_mgr and skill_mgr.active_names():
            print(f"Active skills:  {', '.join(skill_mgr.active_names())}")
        print(
            f"Saved to:       "
            f"{workspace / '.nirmaan' / 'sessions' / (session.metadata.session_id + '.json')}"
        )
        print()
        return False

    if cmd == "/compact":
        agent.state.messages = context_mgr.force_compact_messages(agent.state.messages)
        meta = context_mgr.last_compaction
        if meta and meta.did_compact:
            save_session_state()
            print(f"[compact] {meta.before_tokens} → {meta.after_tokens} approx tokens")
            if meta.stable_prefix_preserved:
                print("[compact] Stable prefix preserved for provider cache.")
            print()
        else:
            print()
        return False

    if cmd == "/model":
        if arg:
            agent.config.model = arg
            context_mgr.model = arg
            session.metadata.model = arg
            print(f"[model] Switched to {arg}\n")
        else:
            print(f"Current model: {agent.config.model}\n")
        return False

    if cmd == "/sessions":
        print_sessions(workspace)
        print()
        return False

    if cmd == "/skill":
        if skill_mgr is None:
            print("Skills are not available.\n")
            return False
        subcmd, subarg = (arg.split(maxsplit=1) + [""])[:2] if arg else ("list", "")
        subcmd = subcmd.lower()
        if subcmd == "list":
            skills = skill_mgr.list_skills()
            if not skills:
                print("No skills in .nirmaan/skills/\n")
                return False
            for skill in skills:
                active = " *" if skill.name in skill_mgr.active else ""
                print(f"  {skill.name}{active} — {skill.description or '(no description)'}")
            if skill_mgr.active_names():
                print(f"\nActive: {', '.join(skill_mgr.active_names())}")
            print()
            return False
        if subcmd == "load":
            if not subarg:
                print("Usage: /skill load NAME\n")
                return False
            if skill_mgr.activate(subarg):
                session.active_skills = skill_mgr.active_names()
                agent.system_extra = skill_mgr.system_extra()
                save_session_state()
                print(f"[skill] Activated {subarg}\n")
            else:
                print(f"Unknown skill: {subarg}\n")
            return False
        if subcmd == "unload":
            if not subarg:
                print("Usage: /skill unload NAME\n")
                return False
            skill_mgr.deactivate(subarg)
            session.active_skills = skill_mgr.active_names()
            agent.system_extra = skill_mgr.system_extra()
            save_session_state()
            print(f"[skill] Deactivated {subarg}\n")
            return False
        print("Usage: /skill list | load NAME | unload NAME\n")
        return False

    print(f"Unknown command: {cmd}. Type /help for commands.\n")
    return False
