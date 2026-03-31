"""
Short-term conversation memory — sliding window over recent turns.

Enforces both a turn limit and a total character budget so the context
window never blows past the LLM's capacity.
"""

from __future__ import annotations

import logging
from typing import Any

import config as cfg

log = logging.getLogger(__name__)


class ShortTermMemory:
    """
    Rolling buffer of conversation messages.

    Eviction happens when *either* limit is exceeded:
      - max_turns  (number of user messages)
      - max_chars  (sum of all message content lengths)
    """

    def __init__(
        self,
        max_turns: int | None = None,
        max_chars: int | None = None,
    ) -> None:
        self._max_turns = max_turns or cfg.SHORT_TERM_MAX_TURNS
        self._max_chars = max_chars or cfg.SHORT_TERM_MAX_CHARS
        self._messages: list[dict[str, Any]] = []
        self._turn_count = 0

    @property
    def messages(self) -> list[dict[str, Any]]:
        return list(self._messages)

    @property
    def turn_count(self) -> int:
        return self._turn_count

    def _total_chars(self) -> int:
        total = 0
        for m in self._messages:
            c = m.get("content")
            if isinstance(c, str):
                total += len(c)
        return total

    def add_user(self, text: str) -> None:
        self._messages.append({"role": "user", "content": text})
        self._turn_count += 1
        self._trim()
        log.debug(
            "short_term add_user turns=%d msgs=%d chars=%d",
            self._turn_count, len(self._messages), self._total_chars(),
        )

    def add_assistant(self, text: str) -> None:
        self._messages.append({"role": "assistant", "content": text})
        log.debug("short_term add_assistant msgs=%d", len(self._messages))

    def add_raw(self, message: dict[str, Any]) -> None:
        """Add an arbitrary message dict (tool calls, tool results, etc.)."""
        self._messages.append(message)

    def build_prompt(self, system: str | None = None) -> list[dict[str, Any]]:
        """Return [system, ...history] ready for the LLM."""
        sys_msg = {"role": "system", "content": system or cfg.SYSTEM_PROMPT}
        return [sys_msg] + self.messages

    def clear(self) -> None:
        self._messages.clear()
        self._turn_count = 0
        log.info("short_term cleared")

    def to_serializable(self) -> list[dict[str, Any]]:
        return list(self._messages)

    def load_from(self, messages: list[dict[str, Any]], turn_count: int = 0) -> None:
        self._messages = list(messages)
        self._turn_count = turn_count or sum(
            1 for m in self._messages if m.get("role") == "user"
        )
        log.info(
            "short_term loaded turns=%d msgs=%d chars=%d",
            self._turn_count, len(self._messages), self._total_chars(),
        )

    def _trim(self) -> None:
        """Remove oldest user+assistant pairs when over turn or char capacity."""
        while True:
            user_indices = [
                i for i, m in enumerate(self._messages) if m.get("role") == "user"
            ]
            over_turns = len(user_indices) > self._max_turns
            over_chars = self._total_chars() > self._max_chars

            if not (over_turns or over_chars):
                break
            if len(user_indices) < 2:
                break

            next_user = user_indices[1]
            evicted = self._messages[:next_user]
            self._messages = self._messages[next_user:]
            log.info(
                "short_term evicted %d messages (turns_over=%s chars_over=%s)",
                len(evicted), over_turns, over_chars,
            )
