"""Memory tools — let the LLM store and recall facts from long-term memory."""

from __future__ import annotations

import json
import logging
from typing import Any

log = logging.getLogger(__name__)

_ltm = None


def set_long_term_memory(ltm) -> None:
    """Called once at startup to inject the LongTermMemory instance."""
    global _ltm
    _ltm = ltm


def remember(fact: str) -> str:
    """Store a fact or preference in long-term memory."""
    if _ltm is None:
        return "Long-term memory not initialised."
    fact_id = _ltm.remember(fact)
    return f"Remembered (id={fact_id}): {fact}"


def recall(query: str) -> str:
    """Search long-term memory for facts matching the query."""
    if _ltm is None:
        return "Long-term memory not initialised."
    results = _ltm.recall(query, n_results=5)
    if not results:
        return "Nothing found in memory for that query."
    lines = []
    for r in results:
        rank = r.get("rank")
        rank_s = f"  (relevance={rank:.1f})" if rank is not None else ""
        lines.append(f"• {r['text']}{rank_s}")
    return "\n".join(lines)


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "remember",
            "description": (
                "Store a fact, preference, or piece of information in long-term memory. "
                "Use when the user says 'remember that...', or when you learn something "
                "important about the user."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "fact": {"type": "string", "description": "The fact or preference to store."},
                },
                "required": ["fact"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recall",
            "description": (
                "Search long-term memory for previously stored facts. "
                "Use when you need context about the user or past conversations."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query to find relevant memories."},
                },
                "required": ["query"],
            },
        },
    },
]

DISPATCH = {
    "remember": remember,
    "recall": recall,
}
