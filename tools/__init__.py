"""
Auto-aggregation of all tool modules.

Each module in this package exposes:
  - TOOL_DEFINITIONS: list[dict]   (OpenAI function schemas)
  - DISPATCH: dict[str, Callable]  (name -> callable)
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable

from tools import (
    applescript_runner,
    clipboard,
    filesystem,
    mac_control,
    memory_tools,
    search,
    shell,
)

log = logging.getLogger(__name__)

_MODULES = [
    search,
    mac_control,
    applescript_runner,
    clipboard,
    filesystem,
    shell,
    memory_tools,
]

_cached_dispatch: dict[str, Callable[..., str]] | None = None


def openai_tool_definitions() -> list[dict[str, Any]]:
    """Collect every module's TOOL_DEFINITIONS into one list."""
    defs: list[dict[str, Any]] = []
    for mod in _MODULES:
        defs.extend(getattr(mod, "TOOL_DEFINITIONS", []))
    return defs


def tool_dispatch() -> dict[str, Callable[..., str]]:
    """Merge every module's DISPATCH into one mapping (cached after first call)."""
    global _cached_dispatch
    if _cached_dispatch is None:
        _cached_dispatch = {}
        for mod in _MODULES:
            _cached_dispatch.update(getattr(mod, "DISPATCH", {}))
    return _cached_dispatch


def run_tool_call(name: str, arguments_json: str) -> str:
    """Execute a single tool by name with JSON arguments (unguarded)."""
    dispatch = tool_dispatch()
    if name not in dispatch:
        return json.dumps({"error": f"Unknown tool: {name}"})
    try:
        args = json.loads(arguments_json) if arguments_json else {}
    except json.JSONDecodeError as exc:
        return json.dumps({"error": f"Invalid JSON arguments: {exc}"})
    try:
        result = dispatch[name](**args)
    except TypeError as exc:
        return json.dumps({"error": f"Bad arguments for {name}: {exc}"})
    return result if isinstance(result, str) else str(result)
