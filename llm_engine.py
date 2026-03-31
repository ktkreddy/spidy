"""OpenAI-compatible chat client pointed at local Ollama with tool calling + Guardian."""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Callable

from openai import OpenAI

import config as cfg

log = logging.getLogger(__name__)

MAX_CONSECUTIVE_FAILURES = 3


class LLMEngine:
    """
    Chat against a local Ollama server using the OpenAI-compatible HTTP API.
    Supports multi-turn tool calling routed through the Guardian.

    Defenses against degenerate tool loops:
      - Deduplication: identical (name, args) pairs return cached results
      - Failure escalation: after N consecutive errors, the LLM is told to stop calling tools
    """

    def __init__(
        self,
        *,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
    ) -> None:
        self._base_url = base_url or cfg.OLLAMA_BASE_URL
        self._model = model or cfg.OLLAMA_MODEL
        key = api_key if api_key is not None else cfg.OLLAMA_API_KEY
        self._client = OpenAI(base_url=self._base_url, api_key=key)
        log.info("LLMEngine init base_url=%s model=%s", self._base_url, self._model)

    @property
    def model(self) -> str:
        return self._model

    def chat_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        tool_runner: Callable[[str, str], str],
        *,
        on_tool_messages: Callable[[list[dict[str, Any]]], None] | None = None,
    ) -> str:
        """
        Run chat completions in a loop until the model returns a plain message.

        `tool_runner(name, arguments_json) -> str` is called for each tool.
        `on_tool_messages` is called with any intermediate messages (assistant + tool)
        so the caller can persist them in short-term memory.
        """
        working = list(messages)
        seen_calls: dict[str, str] = {}
        consecutive_errors = 0

        for round_idx in range(cfg.MAX_TOOL_ROUNDS):
            t_req = time.perf_counter()
            response = self._client.chat.completions.create(
                model=self._model,
                messages=working,
                tools=tools,
            )
            req_ms = (time.perf_counter() - t_req) * 1000
            choice = response.choices[0]
            msg = choice.message
            finish = choice.finish_reason

            usage = getattr(response, "usage", None)
            usage_s = ""
            if usage is not None:
                usage_s = (
                    f" prompt_tokens={getattr(usage, 'prompt_tokens', None)}"
                    f" completion_tokens={getattr(usage, 'completion_tokens', None)}"
                    f" total_tokens={getattr(usage, 'total_tokens', None)}"
                )
            log.info(
                "llm round=%d latency_ms=%.1f finish_reason=%s%s",
                round_idx, req_ms, finish, usage_s,
            )

            if not msg.tool_calls:
                text = (msg.content or "").strip()
                log.info("llm final reply length_chars=%d", len(text))
                return text

            assistant_payload: dict[str, Any] = {
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments or "{}",
                        },
                    }
                    for tc in msg.tool_calls
                ],
            }
            working.append(assistant_payload)
            intermediate: list[dict[str, Any]] = [assistant_payload]

            round_had_error = False
            for tc in msg.tool_calls:
                name = tc.function.name
                raw_args = tc.function.arguments or "{}"
                dedup_key = f"{name}:{raw_args}"

                if dedup_key in seen_calls:
                    result_text = seen_calls[dedup_key]
                    log.info("tool DEDUP hit name=%s (returning cached result)", name)
                else:
                    t_tool = time.perf_counter()
                    result_text = tool_runner(name, raw_args)
                    tool_ms = (time.perf_counter() - t_tool) * 1000
                    log.info(
                        "tool executed name=%s latency_ms=%.1f result_chars=%d",
                        name, tool_ms, len(result_text),
                    )
                    seen_calls[dedup_key] = result_text

                is_error = False
                try:
                    parsed = json.loads(result_text)
                    if isinstance(parsed, dict) and "error" in parsed:
                        is_error = True
                except (json.JSONDecodeError, TypeError):
                    pass

                if is_error:
                    round_had_error = True

                tool_msg = {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": result_text,
                }
                working.append(tool_msg)
                intermediate.append(tool_msg)

            if on_tool_messages:
                on_tool_messages(intermediate)

            if round_had_error:
                consecutive_errors += 1
            else:
                consecutive_errors = 0

            if consecutive_errors >= MAX_CONSECUTIVE_FAILURES:
                log.warning(
                    "llm %d consecutive tool failures — injecting stop directive",
                    consecutive_errors,
                )
                working.append({
                    "role": "system",
                    "content": (
                        "Multiple tool calls have failed in a row. "
                        "Stop calling tools and answer the user's question "
                        "with the information you already have."
                    ),
                })
                consecutive_errors = 0

        log.warning("chat_with_tools exceeded MAX_TOOL_ROUNDS=%d", cfg.MAX_TOOL_ROUNDS)
        return ""
