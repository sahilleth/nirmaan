"""CLI entry point for nirmaan."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from nirmaan import __version__
from nirmaan.agent import AgentTurnError
from nirmaan.bench import export_traces, list_suites, run_suite_mock
from nirmaan.bench_cache import CACHE_PREFIX_SUITE, run_cache_bench_live, run_cache_bench_mock
from nirmaan.bench_live import list_live_suites, run_suite_live
from nirmaan.config import apply_cli_overrides, load_config
from nirmaan.constants import (
    DEFAULT_MAX_CONTEXT_TOKENS,
    DEFAULT_PROVIDER,
    DEFAULT_TEMPERATURE,
)
from nirmaan.demo import run_demo
from nirmaan.env import load_env_files
from nirmaan.events import EventLog, replay_events
from nirmaan.llm import SUPPORTED_PROVIDERS
from nirmaan.mentions import expand_file_mentions
from nirmaan.policy import apply_policy_before_turn
from nirmaan.repl import handle_slash_command, is_slash_command
from nirmaan.replay import format_rerun_report, rerun_tool_calls
from nirmaan.research import compare_bench_reports
from nirmaan.runtime import build_runtime, build_system_extras
from nirmaan.session import create_session, list_sessions, load_session, save_session
from nirmaan.tools import build_tool_registry


def _configure_logging(*, verbose: bool, debug: bool) -> None:
    level = logging.DEBUG if debug else (logging.INFO if verbose else logging.WARNING)
    logging.basicConfig(level=level, format="%(levelname)s: %(message)s", force=True)
    if debug:
        logging.getLogger("nirmaan").setLevel(logging.DEBUG)


def _save_session_state(runtime) -> Path:
    session = runtime.session
    agent = runtime.agent
    context_mgr = runtime.context_mgr
    skill_mgr = runtime.skill_mgr
    workspace = runtime.workspace
    session.messages = agent.state.messages
    session.compaction = context_mgr.state_dict()
    session.token_usage = {
        "prompt": agent.state.token_usage.prompt_tokens,
        "completion": agent.state.token_usage.completion_tokens,
        "total": agent.state.token_usage.total_tokens,
    }
    session.active_skills = skill_mgr.active_names()
    return save_session(workspace, session)


def _add_common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--config",
        default=None,
        help="Path to nirmaan.yaml (default: search workspace)",
    )
    parser.add_argument(
        "--workspace",
        default=".",
        help="Workspace root directory (default: current directory)",
    )
    parser.add_argument("--no-compaction", action="store_true", help="Disable context compaction")
    parser.add_argument("--no-sanitization", action="store_true", help="Disable tool sanitization")
    parser.add_argument("--no-subagents", action="store_true", help="Disable spawn_subagent")
    parser.add_argument("--no-skills", action="store_true", help="Disable skill loading")
    parser.add_argument("--no-verification", action="store_true", help="Disable post-edit checks")
    parser.add_argument("--no-memory", action="store_true", help="Disable episodic memory")
    parser.add_argument("--no-sandbox", action="store_true", help="Disable run_shell sandbox")
    parser.add_argument("--no-graph", action="store_true", help="Disable project graph tools")
    parser.add_argument(
        "--no-policy-learn",
        action="store_true",
        help="Disable learned policy hints",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Disable prompt/KV cache key and cache stats",
    )


def _print_sessions(workspace: Path, *, limit: int = 20) -> None:
    sessions = list_sessions(workspace, limit=limit)
    if not sessions:
        print(f"No sessions in {workspace / '.nirmaan' / 'sessions'}")
        return
    print(f"{'SESSION ID':<36} {'MSGS':>4}  {'STATUS':<5}  {'MODEL'}")
    print("-" * 72)
    for s in sessions:
        status = s.last_turn_status
        model = s.model if len(s.model) <= 28 else s.model[:25] + "..."
        print(f"{s.session_id:<36} {s.message_count:>4}  {status:<5}  {model}")
    print("\nResume with: nirmaan --resume <session_id>")


def _load_replay_events(workspace: Path, session_id: str) -> list[dict]:
    event_log = EventLog(workspace, session_id)
    events = event_log.read_all()
    if events or event_log.path.is_file():
        return events
    sessions_dir = workspace / ".nirmaan" / "sessions"
    matches = sorted(sessions_dir.glob(f"*{session_id}*/events.jsonl"))
    if len(matches) == 1:
        return [
            json.loads(line)
            for line in matches[0].read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    if len(matches) > 1:
        print(f"Multiple sessions match '{session_id}'", file=sys.stderr)
        sys.exit(1)
    print(f"No events found for session: {session_id}", file=sys.stderr)
    sys.exit(1)


def _run_replay(args: argparse.Namespace) -> None:
    workspace = Path(args.workspace).resolve()
    events = _load_replay_events(workspace, args.session_id)
    if getattr(args, "rerun", False):
        registry = build_tool_registry(workspace, include_subagent=False)
        result = rerun_tool_calls(events, registry, dry_run=args.dry_run)
        print(format_rerun_report(result))
        return
    replay_events(events, limit=args.limit)


def _run_demo(args: argparse.Namespace) -> None:
    workspace = Path(args.workspace).resolve()
    run_demo(workspace)


def _run_bench(args: argparse.Namespace) -> None:
    workspace = Path(args.workspace).resolve()
    if args.bench_command == "list":
        print("Available suites:")
        for name in list_suites():
            tag = " (live)" if name in list_live_suites() else ""
            print(f"  - {name}{tag}")
        return
    if args.bench_command == "export-traces":
        out = Path(args.output or workspace / ".nirmaan" / "traces.json")
        count = export_traces(workspace, out)
        print(f"Exported {count} events → {out}")
        return
    if args.bench_command == "run":
        cfg = load_config(workspace, config_path=Path(args.config) if args.config else None)
        cfg = apply_cli_overrides(cfg, args)
        if args.suite == CACHE_PREFIX_SUITE:
            if getattr(args, "live", False):
                report = run_cache_bench_live(workspace, args)
            else:
                report = run_cache_bench_mock(cfg.ablation, workspace=workspace)
        elif getattr(args, "live", False):
            report = run_suite_live(workspace, args.suite, args)
        else:
            report = run_suite_mock(args.suite, cfg.ablation, workspace=workspace)
        print(json.dumps(report.to_dict(), indent=2))
        print(f"Success rate: {report.success_rate:.0%} ({len(report.results)} tasks)")
        out = workspace / ".nirmaan" / f"bench-{args.suite}.json"
        out.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
        print(f"Report saved → {out}")
        return
    if args.bench_command == "compare":
        paths = [Path(p) for p in args.reports]
        comparison = compare_bench_reports(paths)
        print(json.dumps(comparison, indent=2))
        return
    print("Use: nirmaan bench list | run | export-traces | compare", file=sys.stderr)
    sys.exit(1)


def _run_policy(args: argparse.Namespace) -> None:
    workspace = Path(args.workspace).resolve()
    from nirmaan.policy import SessionPolicy
    from nirmaan.policy_learn import PolicyModel, collect_training_data, train_policy

    if args.policy_command == "train":
        try:
            model = train_policy(workspace)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            sys.exit(1)
        print(
            f"Trained policy on {model.samples} sessions → "
            f"{workspace / '.nirmaan' / 'policy_model.json'}"
        )
        return
    if args.policy_command == "eval":
        model = PolicyModel.load(workspace)
        if not model:
            print("No trained model. Run: nirmaan policy train", file=sys.stderr)
            sys.exit(1)
        sessions_dir = workspace / ".nirmaan" / "sessions"
        paths = sorted(sessions_dir.glob("**/events.jsonl"))
        if not paths:
            print("No session events found.", file=sys.stderr)
            sys.exit(1)
        latest = paths[-1]
        policy = SessionPolicy(latest, workspace, use_learned=True)
        hints = policy.hints()
        print(json.dumps(
            {
                "session": latest.parent.name,
                "suggest_compact": hints.suggest_compact,
                "suggest_delegate": hints.suggest_delegate,
                "suggest_approve_caution": hints.suggest_approve_caution,
                "notes": hints.notes,
                "training_samples": model.samples,
                "available_training_sessions": len(collect_training_data(workspace)),
            },
            indent=2,
        ))
        return
    print("Use: nirmaan policy train | eval", file=sys.stderr)
    sys.exit(1)


def _run_graph(args: argparse.Namespace) -> None:
    workspace = Path(args.workspace).resolve()
    from nirmaan.project_graph import ProjectGraph, find_symbol, index_workspace, related_files

    cfg = load_config(workspace, config_path=Path(args.config) if args.config else None)
    graph = ProjectGraph.load(workspace)

    if args.graph_command == "index":
        graph = index_workspace(workspace, max_files=cfg.graph.max_files)
        path = graph.save(workspace)
        print(f"Indexed {len(graph.symbols)} symbols, {len(graph.imports)} import maps → {path}")
        return

    if args.graph_command == "query":
        if not graph.symbols:
            graph = index_workspace(workspace, max_files=cfg.graph.max_files)
        hits = find_symbol(graph, args.name)
        if not hits:
            print(f"No symbols matching '{args.name}'")
            return
        for sym in hits:
            print(f"{sym.kind} {sym.name} @ {sym.path}:{sym.line}")
        return

    if args.graph_command == "related":
        if not graph.symbols:
            graph = index_workspace(workspace, max_files=cfg.graph.max_files)
        for path in related_files(graph, args.path):
            print(path)
        return

    print("Use: nirmaan graph index | query | related", file=sys.stderr)
    sys.exit(1)


def _run_sessions(args: argparse.Namespace) -> None:
    workspace = Path(args.workspace).resolve()
    if args.sessions_command == "list":
        _print_sessions(workspace, limit=args.limit)
        return
    if args.sessions_command == "show":
        try:
            session = load_session(workspace, args.session_id)
            payload = {
                "session_id": session.metadata.session_id,
                "model": session.metadata.model,
                "messages": session.metadata.message_count,
                "last_turn_status": session.last_turn_status,
                "active_skills": session.active_skills,
                "compaction": session.compaction,
            }
        except FileNotFoundError:
            events_path = workspace / ".nirmaan" / "sessions" / args.session_id / "events.jsonl"
            if not events_path.is_file():
                sessions_root = workspace / ".nirmaan" / "sessions"
                pattern = f"*{args.session_id}*/events.jsonl"
                matches = list(sessions_root.glob(pattern))
                events_path = matches[0] if len(matches) == 1 else events_path
            if not events_path.is_file():
                print(f"Error: Session not found: {args.session_id}", file=sys.stderr)
                sys.exit(1)
            events = EventLog(workspace, events_path.parent.name).read_all()
            kinds: dict[str, int] = {}
            for e in events:
                k = str(e.get("kind", "?"))
                kinds[k] = kinds.get(k, 0) + 1
            payload = {
                "session_id": events_path.parent.name,
                "source": "events.jsonl",
                "events": len(events),
                "kinds": kinds,
                "path": str(events_path),
            }
        print(json.dumps(payload, indent=2, default=str))
        return
    print("Use: nirmaan sessions list | show", file=sys.stderr)
    sys.exit(1)


def _run_repl(args: argparse.Namespace) -> None:
    workspace = Path(args.workspace).resolve()
    loaded_env = load_env_files(workspace)
    app_cfg = load_config(
        workspace,
        config_path=Path(args.config) if args.config else None,
    )
    app_cfg = apply_cli_overrides(app_cfg, args)

    if not 0.0 <= args.temperature <= 2.0:
        print("Error: --temperature must be between 0.0 and 2.0.", file=sys.stderr)
        sys.exit(1)
    if args.max_context_tokens < 1000:
        print("Error: --max-context-tokens must be at least 1000.", file=sys.stderr)
        sys.exit(1)

    verbose = args.verbose or args.debug
    _configure_logging(verbose=verbose, debug=args.debug)

    if args.resume:
        try:
            session = load_session(workspace, args.resume)
        except (FileNotFoundError, ValueError, OSError) as exc:
            print(f"Error loading session: {exc}", file=sys.stderr)
            sys.exit(1)
        print(
            f"Resumed session {session.metadata.session_id} "
            f"({session.metadata.message_count} messages)"
        )
    else:
        model = app_cfg.model or args.model or "default"
        session = create_session(model, workspace)
        print(f"Session {session.metadata.session_id}")

    try:
        runtime = build_runtime(workspace, args, session=session, loaded_env=loaded_env)
    except (ValueError, ConnectionError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    if args.resume:
        runtime.skill_mgr.load_from_list(session.active_skills)
        runtime.agent.config.model = session.metadata.model
        runtime.context_mgr.model = session.metadata.model

    runtime.agent.state.messages = list(session.messages)
    if session.compaction:
        runtime.context_mgr.load_state(session.compaction)

    style = runtime.style
    llm = runtime.llm
    agent = runtime.agent
    context_mgr = runtime.context_mgr
    event_log = runtime.event_log
    skill_mgr = runtime.skill_mgr
    session = runtime.session

    env_note = ""
    if loaded_env:
        env_note = " env=" + ",".join(str(p.relative_to(workspace)) for p in loaded_env)

    print(
        f"{style.agent_label()} v{__version__} — "
        "The smallest fully-instrumented open agent harness for studying "
        "compaction, safety, and delegation."
    )
    print(
        f"provider={llm.config.provider} model={agent.config.model} "
        f"temperature={agent.config.temperature} "
        f"max_context={context_mgr.max_context_tokens} workspace={workspace}{env_note}"
    )
    print(style.meta("Config: nirmaan.yaml + CLI overrides"))
    print("Type a message, @path, /help, or /exit. Try: nirmaan demo | bench list")
    print()

    while True:
        try:
            user_input = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nBye.")
            break

        if not user_input:
            continue

        if is_slash_command(user_input):
            should_exit = handle_slash_command(
                user_input,
                agent=agent,
                context_mgr=context_mgr,
                session=session,
                workspace=workspace,
                style=style,
                print_sessions=lambda ws: _print_sessions(ws),
                save_session_state=lambda: _save_session_state(runtime),
                skill_mgr=skill_mgr,
            )
            if should_exit:
                break
            continue

        if user_input.lower() in {"exit", "quit"}:
            print("Bye.")
            break

        expanded_input = expand_file_mentions(user_input, workspace)
        runtime.audit.scan_text("user", expanded_input)
        context_mgr.on_user_message(expanded_input)
        messages_before_turn = list(agent.state.messages)
        agent.add_user_message(expanded_input)

        if runtime.app_config.features.compaction and runtime.app_config.ablation.compaction:
            agent.state.messages = context_mgr.maybe_compact_messages(agent.state.messages)
            if context_mgr.last_compaction and context_mgr.last_compaction.did_compact:
                event_log.emit("compact", **context_mgr.last_compaction.to_event_data())

        if runtime.app_config.features.skills and runtime.app_config.ablation.skills:
            activated = skill_mgr.auto_activate_from_message(expanded_input)
            if activated:
                print(style.meta(f"[skill] auto-activated: {', '.join(activated)}"))

        if runtime.app_config.policy_learn.enabled:
            hints = runtime.policy.hints()
            actions = apply_policy_before_turn(
                hints,
                agent=agent,
                context_mgr=context_mgr,
                event_log=event_log,
                compaction_enabled=(
                    runtime.app_config.features.compaction
                    and runtime.app_config.ablation.compaction
                ),
                cache_enabled=runtime.app_config.cache.enabled,
            )
            if actions.did_compact:
                print(style.meta("[policy] triggered compaction"))
            if actions.require_approval:
                print(style.meta("[policy] requiring tool approval this turn"))

        agent.system_extra = build_system_extras(runtime, expanded_input)
        print(f"\n{style.agent_label()}> ", end="", flush=True)

        turn_failed = False
        turn_error_message: str | None = None
        try:
            result = agent.run_turn()
        except AgentTurnError as exc:
            turn_failed = True
            turn_error_message = str(exc)
            agent.state.messages = list(messages_before_turn)
            print(style.error(f"\n[error] {exc}"), flush=True)
            result = None

        if not turn_failed:
            usage = agent.state.turn_usage
            ctx_tokens = context_mgr.token_count(agent.state.messages)
            cache_note = ""
            if usage.cached_tokens:
                rate = usage.cached_tokens / usage.prompt_tokens if usage.prompt_tokens else 0
                cache_note = f" cached={usage.cached_tokens} ({rate:.0%} prefix hit)"
            print(
                style.meta(
                    f"\n[tokens] turn={usage.total_tokens} session≈{ctx_tokens} "
                    f"(prompt={usage.prompt_tokens} completion={usage.completion_tokens}, "
                    f"source={agent.state.turn_usage_source}){cache_note}"
                )
            )
            if result is None:
                print(style.warn("[stopped] Agent halted due to loop detection.\n"))
            elif runtime.app_config.features.memory and runtime.app_config.ablation.memory:
                runtime.memory.append(result[:500], tags=["turn"])
            session.last_turn_status = "ok"
            session.last_turn_error = None
        else:
            print(style.warn("[turn failed] Session history was not updated for this turn.\n"))
            session.last_turn_status = "error"
            session.last_turn_error = turn_error_message
            event_log.emit("error", message=turn_error_message)

        path = _save_session_state(runtime)
        print(style.meta(f"[session] saved → {path}\n"))

    if runtime.mcp_bridge:
        runtime.mcp_bridge.shutdown()
    try:
        from nirmaan.telemetry import shutdown_telemetry

        shutdown_telemetry()
    except Exception:
        pass


def main() -> None:
    common = argparse.ArgumentParser(add_help=False)
    _add_common_args(common)

    parser = argparse.ArgumentParser(
        prog="nirmaan",
        description="Terminal-based model-agnostic AI coding agent",
        parents=[common],
    )
    parser.add_argument(
        "--provider",
        choices=SUPPORTED_PROVIDERS,
        default=DEFAULT_PROVIDER,
        help=f"LLM backend (default: {DEFAULT_PROVIDER})",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Model id (provider default if omitted)",
    )
    parser.add_argument(
        "--base-url",
        default=None,
        help="OpenAI-compatible API base URL (vllm, ollama, openai)",
    )
    parser.add_argument(
        "--api-key",
        default=None,
        help="API key override (else provider env vars)",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=DEFAULT_TEMPERATURE,
        help=f"Sampling temperature (default: {DEFAULT_TEMPERATURE})",
    )
    parser.add_argument(
        "--yolo",
        action="store_true",
        help="Skip all tool confirmation prompts",
    )
    parser.add_argument(
        "--safe-only",
        action="store_true",
        help="Block mutating and dangerous tools",
    )
    parser.add_argument(
        "--resume",
        metavar="SESSION_ID",
        help="Resume a prior session by id",
    )
    parser.add_argument(
        "--max-context-tokens",
        type=int,
        default=DEFAULT_MAX_CONTEXT_TOKENS,
        help=(
            "Compact history when session exceeds this many tokens "
            f"(default: {DEFAULT_MAX_CONTEXT_TOKENS})"
        ),
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Show API debug details (failed_generation, response body)",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug logging (implies --verbose)",
    )
    parser.add_argument(
        "--color",
        action="store_true",
        help="Force colored output (default: auto when stdout is a TTY)",
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="Disable colored output",
    )
    parser.add_argument(
        "--mcp",
        action="store_true",
        help="Load tools from MCP servers (requires pip install -e \".[mcp]\")",
    )
    parser.add_argument("--telemetry", action="store_true", help="Enable OpenTelemetry export")

    subparsers = parser.add_subparsers(dest="command")
    sessions_parser = subparsers.add_parser(
        "sessions",
        help="Session management",
        parents=[common],
    )
    sessions_sub = sessions_parser.add_subparsers(dest="sessions_command")
    list_parser = sessions_sub.add_parser("list", help="List saved sessions", parents=[common])
    list_parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Maximum sessions to show (default: 20)",
    )
    show_parser = sessions_sub.add_parser(
        "show",
        help="Show session metadata",
        parents=[common],
    )
    show_parser.add_argument("session_id", help="Session id")

    replay_parser = subparsers.add_parser(
        "replay",
        help="Replay append-only event log for a session",
        parents=[common],
    )
    replay_parser.add_argument(
        "session_id",
        help="Session id (partial match supported)",
    )
    replay_parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Show only the last N events",
    )
    replay_parser.add_argument(
        "--rerun",
        action="store_true",
        help="Re-execute recorded tool calls (no LLM)",
    )
    replay_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="With --rerun, list calls without executing",
    )

    demo_parser = subparsers.add_parser(
        "demo",
        help="Mock demo session (no API key)",
        parents=[common],
    )
    _ = demo_parser

    bench_parser = subparsers.add_parser(
        "bench",
        help="Benchmark suites and trace export",
        parents=[common],
    )
    bench_sub = bench_parser.add_subparsers(dest="bench_command")
    bench_sub.add_parser("list", help="List benchmark suites", parents=[common])
    bench_run = bench_sub.add_parser("run", help="Run a benchmark suite", parents=[common])
    bench_run.add_argument("--suite", default="harness-smoke", help="Suite name")
    bench_run.add_argument(
        "--live",
        action="store_true",
        help="Run live suite with real LLM agent (humaneval-mini, swe-lite-mini)",
    )
    bench_export = bench_sub.add_parser(
        "export-traces",
        help="Export events.jsonl dataset",
        parents=[common],
    )
    bench_export.add_argument(
        "--output",
        default=None,
        help="Output JSON path (default: .nirmaan/traces.json)",
    )
    bench_compare = bench_sub.add_parser(
        "compare",
        help="Compare bench JSON reports",
        parents=[common],
    )
    bench_compare.add_argument(
        "reports",
        nargs="+",
        help="Paths to bench-*.json report files",
    )

    policy_parser = subparsers.add_parser(
        "policy",
        help="Train or evaluate offline learned policy",
        parents=[common],
    )
    policy_sub = policy_parser.add_subparsers(dest="policy_command")
    policy_sub.add_parser("train", help="Train policy from session events", parents=[common])
    policy_sub.add_parser("eval", help="Evaluate hints on latest session", parents=[common])

    graph_parser = subparsers.add_parser(
        "graph",
        help="Project symbol graph",
        parents=[common],
    )
    graph_sub = graph_parser.add_subparsers(dest="graph_command")
    graph_sub.add_parser("index", help="Rebuild symbol index", parents=[common])
    graph_query = graph_sub.add_parser("query", help="Find symbols by name", parents=[common])
    graph_query.add_argument("name", help="Symbol name or substring")
    graph_related = graph_sub.add_parser(
        "related",
        help="Files related to a path",
        parents=[common],
    )
    graph_related.add_argument("path", help="File path")

    args = parser.parse_args()

    if args.no_color and args.color:
        print("Error: --color and --no-color are mutually exclusive.", file=sys.stderr)
        sys.exit(1)
    if args.no_color:
        args.color = False
    elif not args.color:
        args.color = None  # auto-detect in TerminalStyle

    if args.yolo and args.safe_only:
        print("Error: --yolo and --safe-only are mutually exclusive.", file=sys.stderr)
        sys.exit(1)

    if args.command == "sessions":
        _run_sessions(args)
        return

    if args.command == "replay":
        _run_replay(args)
        return

    if args.command == "demo":
        _run_demo(args)
        return

    if args.command == "bench":
        _run_bench(args)
        return

    if args.command == "policy":
        _run_policy(args)
        return

    if args.command == "graph":
        if args.graph_command:
            _run_graph(args)
            return
        graph_parser.print_help()
        sys.exit(1)
        sys.exit(1)

    if not hasattr(args, "mcp"):
        args.mcp = False

    _run_repl(args)


if __name__ == "__main__":
    main()
