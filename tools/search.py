"""Web search tool using DuckDuckGo."""

from __future__ import annotations

import logging
import re
import time

from duckduckgo_search import DDGS

log = logging.getLogger(__name__)

_URL_RE = re.compile(
    r"https?://|ftp://|"
    r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b|"
    r"\blocalhost\b|"
    r"\b[a-zA-Z0-9-]+\.[a-zA-Z]{2,}\s*/",
    re.IGNORECASE,
)


def search_web(query: str) -> str:
    """Search the web via DuckDuckGo and return a compact text summary."""
    t0 = time.perf_counter()
    query = (query or "").strip()
    if not query:
        return "No search query was provided."

    if _URL_RE.search(query):
        log.warning("search_web BLOCKED query containing URL/IP: %r", query[:200])
        return (
            '{"error": "Search queries must not contain URLs or IP addresses. '
            'Provide natural-language search terms instead."}'
        )

    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=5))
    except Exception as exc:
        log.exception("search_web failed")
        return f"Search failed: {exc}"

    elapsed_ms = (time.perf_counter() - t0) * 1000
    log.info("search_web query=%r results=%d latency_ms=%.1f", query, len(results), elapsed_ms)

    lines: list[str] = []
    for i, r in enumerate(results, start=1):
        title = r.get("title", "")
        href = r.get("href", "")
        body = r.get("body", "")
        lines.append(f"{i}. {title}\n   URL: {href}\n   {body}")

    return "\n\n".join(lines) if lines else "No results returned for that query."


TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "search_web",
            "description": (
                "Search the public web via DuckDuckGo. Use for current events, facts, "
                "or anything that needs up-to-date information. "
                "Do NOT pass URLs or IP addresses as queries — use natural language only."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Concise natural-language search query. No URLs."},
                },
                "required": ["query"],
            },
        },
    }
]

DISPATCH = {"search_web": search_web}
