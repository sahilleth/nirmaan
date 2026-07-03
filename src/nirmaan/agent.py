"""Core agent loop — model calls, streaming, tool execution."""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from nirmaan.constants import (
    DEFAULT_TEMPERATURE,
    MAX_TOOL_USE_RETRIES,
    MIN_RETRY_TEMPERATURE,
    SAFETY_SYSTEM_BLOCK,
    TOOL_USE_RETRY_TEMPERATURE_STEP,
)
from nirmaan.context import estimate_tokens
from nirmaan.events import EventLog
from nirmaan.hooks import HookRunner
from nirmaan.llm import (
    LLMClient,
    extract_api_error_details,
    is_retriable_api_error,
    is_tool_use_failed,
    usage_from_chunk,
)
from nirmaan.terminal import TerminalStyle
from nirmaan.tools import (
    ToolDefinition,
    execute_tool,
    get_openai_tool_schemas,
)

logger = logging.getLogger("nirmaan.agent")


def stream_delta_text(delta: Any) -> str:
    """Extract visible text from a stream delta (content and/or reasoning fields)."""
    parts: list[str] = []
    if isinstance(delta.content, str) and delta.content:
        parts.append(delta.content)
    for attr in ("reasoning", "reasoning_content"):
        value = getattr(delta, attr, None)
        if isinstance(value, str) and value:
            parts.append(value)
    return "".join(parts)


@dataclass
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cached_tokens: int = 0

    def add(self, usage: Any) -> None:
        if usage is None:
            return
        from nirmaan.cache import extract_cache_stats

        stats = extract_cache_stats(usage)
        self.prompt_tokens += stats.prompt_tokens
        self.completion_tokens += stats.completion_tokens
        self.total_tokens += stats.total_tokens
        self.cached_tokens += stats.cached_tokens


@dataclass
class AgentConfig:
    model: str
    yolo: bool = False
    safe_only: bool = False
    temperature: float = DEFAULT_TEMPERATURE
    max_tool_use_retries: int = MAX_TOOL_USE_RETRIES
    verbose: bool = False
    prompt_cache_key: str | None = None
    cache_enabled: bool = True


@dataclass
class AgentState:
    messages: list[dict[str, Any]] = field(default_factory=list)
    token_usage: TokenUsage = field(default_factory=TokenUsage)
    turn_usage: TokenUsage = field(default_factory=TokenUsage)
    turn_usage_source: str = "api"  # "api" | "estimated"
    loop_signature: tuple[str, str] | None = None
    loop_repeat_count: int = 0

class AgentTurnError(Exception):
    """Raised when a turn fails due to an unrecoverable API error."""

    def __init__(
        self,
        message: str,
        *,
        failed_generation: str | None = None,
        error_type: str = "APIError",
    ) -> None:
        super().__init__(message)
        self.failed_generation = failed_generation
        self.error_type = error_type


def _log_and_report_api_error(exc: BaseException, *, verbose: bool = False) -> AgentTurnError:
    details = extract_api_error_details(exc)
    logger.error("LLM API error (%s): %s", details["type"], details["message"])
    if verbose and details["body"] is not None:
        logger.error(
            "LLM response body: %s",
            json.dumps(details["body"], indent=2, default=str),
        )
        print(
            "\n[debug] response body:\n"
            f"{json.dumps(details['body'], indent=2, default=str)}",
            flush=True,
        )
    elif details["body"] is not None:
        logger.debug(
            "LLM response body: %s",
            json.dumps(details["body"], indent=2, default=str),
        )
    if details["failed_generation"]:
        logger.error("failed_generation:\n%s", details["failed_generation"])
        if verbose:
            print(
                f"\n[debug] failed_generation:\n{details['failed_generation']}",
                flush=True,
            )

    user_message = f"API error ({details['type']}): {details['message']}"
    if details["failed_generation"] and verbose:
        user_message += " (see [debug] failed_generation above)"
    elif details["failed_generation"]:
        user_message += " (run with --verbose for failed_generation details)"

    return AgentTurnError(
        user_message,
        failed_generation=details["failed_generation"],
        error_type=details["type"],
    )


def build_system_message(extra: str = "") -> dict[str, str]:
    content = SAFETY_SYSTEM_BLOCK
    if extra:
        content = content + "\n\n" + extra
    return {"role": "system", "content": content}


def _tool_call_signature(name: str, arguments: str) -> tuple[str, str]:
    return (name, arguments)


def _parse_tool_arguments(raw: str) -> dict[str, Any]:
    try:
        return json.loads(raw) if raw else {}
    except json.JSONDecodeError as exc:
        return {"__parse_error": str(exc)}


def _estimate_round_tokens(
    api_messages: list[dict[str, Any]],
    assistant_content: str,
    tool_calls: list[dict[str, Any]],
) -> TokenUsage:
    prompt_tokens = estimate_tokens(api_messages)
    completion_messages: list[dict[str, Any]] = [
        {"role": "assistant", "content": assistant_content or ""},
    ]
    if tool_calls:
        completion_messages[0]["tool_calls"] = tool_calls
    completion_tokens = estimate_tokens(completion_messages)
    return TokenUsage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
    )


class Agent:
    def __init__(
        self,
        llm: LLMClient,
        registry: dict[str, ToolDefinition],
        config: AgentConfig,
        *,
        approve_tool: Callable[[str, dict[str, Any], str], bool] | None = None,
        sanitize_tool_output: Callable[[str, str], str] | None = None,
        on_tool_executed: Callable[[str, dict[str, Any], str], None] | None = None,
        style: TerminalStyle | None = None,
        event_log: EventLog | None = None,
        hook_runner: HookRunner | None = None,
        system_extra: str = "",
        quiet: bool = False,
        observation_builder: Callable[[str, dict[str, Any], str], str] | None = None,
    ) -> None:
        self.llm = llm
        self.registry = registry
        self.config = config
        self.tools = get_openai_tool_schemas(registry)
        self.state = AgentState()
        self.approve_tool = approve_tool
        self.sanitize_tool_output = sanitize_tool_output
        self.on_tool_executed = on_tool_executed
        self.style = style or TerminalStyle()
        self.event_log = event_log
        self.hook_runner = hook_runner
        self.system_extra = system_extra
        self.quiet = quiet
        self.observation_builder = observation_builder

    def reset_turn_usage(self) -> None:
        self.state.turn_usage = TokenUsage()
        self.state.turn_usage_source = "api"

    def add_user_message(self, content: str) -> None:
        self.state.messages.append({"role": "user", "content": content})

    def _api_messages(self) -> list[dict[str, Any]]:
        return [build_system_message(extra=self.system_extra)] + self.state.messages

    def _emit(self, kind: str, **data: Any) -> None:
        if self.event_log:
            self.event_log.emit(kind, **data)

    def _emit_cache_stats(self) -> None:
        if not self.config.cache_enabled:
            return
        from nirmaan.cache import prefix_fingerprint

        usage = self.state.turn_usage
        if usage.prompt_tokens <= 0 and usage.cached_tokens <= 0:
            return
        fp = prefix_fingerprint(self._api_messages())
        self._emit(
            "cache_stats",
            prompt_tokens=usage.prompt_tokens,
            cached_tokens=usage.cached_tokens,
            cache_hit_rate=round(
                usage.cached_tokens / usage.prompt_tokens, 4
            )
            if usage.prompt_tokens
            else 0.0,
            prefix_fingerprint=fp,
            prompt_cache_key=self.config.prompt_cache_key or "",
        )

    def _print(self, text: str, *, end: str = "\n", flush: bool = True) -> None:
        if self.quiet:
            return
        sys.stdout.write(text)
        if end:
            sys.stdout.write(end)
        if flush:
            sys.stdout.flush()

    def _stream_response(self, *, temperature: float) -> Any:
        cache_key = self.config.prompt_cache_key if self.config.cache_enabled else None
        return self.llm.stream_chat(
            model=self.config.model,
            messages=self._api_messages(),
            tools=self.tools,
            temperature=temperature,
            prompt_cache_key=cache_key,
        )

    def _consume_stream(
        self, *, temperature: float
    ) -> tuple[str, dict[int, dict[str, Any]], bool]:
        """Stream one model response; buffer text until the stream succeeds."""
        stream = self._stream_response(temperature=temperature)
        tool_calls_acc: dict[int, dict[str, Any]] = {}
        content_parts: list[str] = []
        round_had_api_usage = False

        for chunk in stream:
            usage = usage_from_chunk(chunk)
            if usage:
                round_had_api_usage = True
                self.state.token_usage.add(usage)
                self.state.turn_usage.add(usage)

            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta

            text = stream_delta_text(delta)
            if text:
                content_parts.append(text)

            if delta.tool_calls:
                for tc in delta.tool_calls:
                    idx = tc.index
                    if idx not in tool_calls_acc:
                        tool_calls_acc[idx] = {
                            "id": tc.id or "",
                            "type": "function",
                            "function": {"name": "", "arguments": ""},
                        }
                    if tc.id:
                        tool_calls_acc[idx]["id"] = tc.id
                    if tc.function:
                        if tc.function.name:
                            tool_calls_acc[idx]["function"]["name"] = tc.function.name
                        if tc.function.arguments:
                            tool_calls_acc[idx]["function"]["arguments"] += tc.function.arguments

        assistant_content = "".join(content_parts)
        if assistant_content:
            self._print(assistant_content, end="", flush=True)
        return assistant_content, tool_calls_acc, round_had_api_usage

    def _stream_with_retries(
        self,
    ) -> tuple[str, dict[int, dict[str, Any]], bool]:
        """Call the model with retries on malformed tool-call generation errors."""
        temperature = self.config.temperature
        last_exc: BaseException | None = None

        for attempt in range(1, self.config.max_tool_use_retries + 1):
            try:
                return self._consume_stream(temperature=temperature)
            except Exception as exc:
                if not is_retriable_api_error(exc):
                    raise
                last_exc = exc
                if is_tool_use_failed(exc) and attempt < self.config.max_tool_use_retries:
                    temperature = max(
                        temperature - TOOL_USE_RETRY_TEMPERATURE_STEP,
                        MIN_RETRY_TEMPERATURE,
                    )
                    details = extract_api_error_details(exc)
                    print(
                        f"\n{self.style.warn('[retry]')} Tool call generation failed "
                        f"(attempt {attempt}/{self.config.max_tool_use_retries}), "
                        f"retrying at temperature={temperature:.2f}...",
                        flush=True,
                    )
                    if details["failed_generation"]:
                        logger.warning(
                            "tool_use_failed attempt %s failed_generation:\n%s",
                            attempt,
                            details["failed_generation"],
                        )
                    continue
                raise

        assert last_exc is not None
        raise last_exc

    def run_turn(self) -> str | None:
        """Run agent loop until plain-text response. Returns final text or None on loop detect."""
        self.reset_turn_usage()
        final_text_parts: list[str] = []
        got_api_usage = False
        turn_checkpoint = len(self.state.messages)
        user_message = ""
        for msg in reversed(self.state.messages):
            if msg.get("role") == "user":
                user_message = str(msg.get("content", ""))
                break

        if self.hook_runner:
            hook_result = self.hook_runner.pre_turn({"message": user_message})
            if not hook_result.allow:
                self._emit("hook_block", phase="pre_turn", message=hook_result.message)
                raise AgentTurnError(
                    f"Blocked by pre_turn hook: {hook_result.message}",
                    error_type="HookBlocked",
                )

        self._emit("turn_start", message=user_message)

        while True:
            api_messages = self._api_messages()

            try:
                assistant_content, tool_calls_acc, round_had_api_usage = (
                    self._stream_with_retries()
                )
                if round_had_api_usage:
                    got_api_usage = True
            except Exception as exc:
                if is_retriable_api_error(exc):
                    self.state.messages = self.state.messages[:turn_checkpoint]
                    raise _log_and_report_api_error(exc, verbose=self.config.verbose) from exc
                self.state.messages = self.state.messages[:turn_checkpoint]
                logger.exception("Unexpected error during agent turn")
                raise AgentTurnError(
                    f"Unexpected error: {exc}",
                    error_type=type(exc).__name__,
                ) from exc

            tool_calls = [tool_calls_acc[i] for i in sorted(tool_calls_acc)]

            if not round_had_api_usage:
                estimated = _estimate_round_tokens(
                    api_messages, assistant_content, tool_calls
                )
                self.state.token_usage.prompt_tokens += estimated.prompt_tokens
                self.state.token_usage.completion_tokens += estimated.completion_tokens
                self.state.token_usage.total_tokens += estimated.total_tokens
                self.state.turn_usage.prompt_tokens += estimated.prompt_tokens
                self.state.turn_usage.completion_tokens += estimated.completion_tokens
                self.state.turn_usage.total_tokens += estimated.total_tokens

            if assistant_content:
                self._print("", end="\n")

            if not tool_calls:
                final_text_parts.append(assistant_content)
                self.state.turn_usage_source = "api" if got_api_usage else "estimated"
                result = "".join(final_text_parts) if final_text_parts else assistant_content
                self._emit_cache_stats()
                self._emit("turn_end", result=result, tokens=self.state.turn_usage.total_tokens)
                if self.hook_runner:
                    self.hook_runner.post_turn({"result": result})
                return result

            assistant_msg: dict[str, Any] = {
                "role": "assistant",
                "content": assistant_content or None,
            }
            if tool_calls:
                assistant_msg["tool_calls"] = tool_calls
            self.state.messages.append(assistant_msg)

            for tc in tool_calls:
                name = tc["function"]["name"]
                args_raw = tc["function"]["arguments"]
                args = _parse_tool_arguments(args_raw)

                self._print(f"\n{self.style.tool(f'[tool] {name}({args_raw})')}")

                if self.hook_runner:
                    hook_result = self.hook_runner.pre_tool(
                        {"name": name, "arguments": args}
                    )
                    if not hook_result.allow:
                        result = f"Blocked by pre_tool hook: {hook_result.message}"
                        self._emit(
                            "hook_block",
                            phase="pre_tool",
                            tool=name,
                            message=hook_result.message,
                        )
                        self._print(self.style.warn(f"[blocked] {result}"))
                        self.state.messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc["id"],
                                "content": result,
                            }
                        )
                        continue

                self._emit("tool_call", name=name, arguments=args)

                sig = _tool_call_signature(name, args_raw)
                if sig == self.state.loop_signature:
                    self.state.loop_repeat_count += 1
                else:
                    self.state.loop_signature = sig
                    self.state.loop_repeat_count = 1

                if self.state.loop_repeat_count >= 3:
                    warning = (
                        f"Loop detected: tool '{name}' called with identical arguments "
                        f"{self.state.loop_repeat_count} times in a row. Stopping."
                    )
                    self._print(f"\n{self.style.warn('⚠')} {warning}")
                    self._emit("turn_end", result=None, reason="loop_detected")
                    if self.hook_runner:
                        self.hook_runner.post_turn({"result": None, "reason": "loop_detected"})
                    return None

                if name not in self.registry:
                    result = f"Error: unknown tool '{name}'"
                    self._print(self.style.error(f"[error] {result}"))
                elif self.config.safe_only and self.registry[name].category != "safe":
                    result = f"Blocked: tool '{name}' is not allowed in --safe-only mode."
                    self._print(self.style.warn(f"[blocked] {result}"))
                elif self.approve_tool and not self.approve_tool(name, args, args_raw):
                    result = f"User denied execution of tool '{name}'."
                    self._print(self.style.warn(f"[denied] {result}"))
                else:
                    result = execute_tool(self.registry, name, args)
                    if self.on_tool_executed:
                        self.on_tool_executed(name, args, result)

                if self.sanitize_tool_output:
                    result = self.sanitize_tool_output(name, result)

                if self.observation_builder:
                    result = self.observation_builder(name, args, result)

                preview = result if len(result) <= 400 else result[:400] + "…"
                self._print(self.style.tool_result(f"[result] {preview}"))
                self._emit("tool_result", name=name, preview=preview)
                if self.hook_runner:
                    self.hook_runner.post_tool(
                        {"name": name, "arguments": args, "result_preview": preview}
                    )

                self.state.messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": result,
                    }
                )
