"""Generic AppleScript executor tool."""

from __future__ import annotations

import logging
import subprocess

log = logging.getLogger(__name__)


def run_applescript(script: str) -> str:
    """Execute an arbitrary AppleScript snippet and return stdout."""
    r = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True, text=True, timeout=30,
    )
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or f"osascript exit {r.returncode}")
    log.info("run_applescript len=%d", len(script))
    return r.stdout.strip() or "AppleScript executed successfully."


TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "run_applescript",
            "description": (
                "Execute an AppleScript snippet on macOS. Use for Calendar, Contacts, "
                "Messages, Finder automation, or any system-level scripting. "
                "Note: 'do shell script' is blocked by security policy."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "script": {"type": "string", "description": "The AppleScript code to execute."},
                },
                "required": ["script"],
            },
        },
    }
]

DISPATCH = {"run_applescript": run_applescript}
