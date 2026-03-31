"""Clipboard read/write tools using pbcopy and pbpaste."""

from __future__ import annotations

import logging
import subprocess

log = logging.getLogger(__name__)


def clipboard_read() -> str:
    """Read the current macOS clipboard contents."""
    r = subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=5)
    text = r.stdout
    log.info("clipboard_read chars=%d", len(text))
    return text if text else "(clipboard is empty)"


def clipboard_write(text: str) -> str:
    """Write text to the macOS clipboard."""
    subprocess.run(
        ["pbcopy"], input=text, text=True, check=True, timeout=5,
    )
    log.info("clipboard_write chars=%d", len(text))
    return f"Copied {len(text)} characters to clipboard."


TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "clipboard_read",
            "description": "Read the current contents of the macOS clipboard.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "clipboard_write",
            "description": "Write text to the macOS clipboard (replaces current content).",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Text to copy to clipboard."},
                },
                "required": ["text"],
            },
        },
    },
]

DISPATCH = {
    "clipboard_read": clipboard_read,
    "clipboard_write": clipboard_write,
}
