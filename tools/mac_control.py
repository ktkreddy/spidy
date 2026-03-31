"""macOS control tools — apps, volume, brightness, dark mode, notifications, screenshots."""

from __future__ import annotations

import logging
import subprocess
import time
from pathlib import Path

log = logging.getLogger(__name__)


def _sanitize_applescript_str(s: str) -> str:
    """Sanitize a string for safe embedding in AppleScript double-quoted literals.

    Strips control characters (\\n, \\r, \\t, etc.) that AppleScript treats as
    command delimiters, then escapes backslashes and double quotes.
    """
    cleaned = "".join(ch for ch in s if ch >= " " or ch == "\t")
    cleaned = cleaned.replace("\t", " ")
    return cleaned.replace("\\", "\\\\").replace('"', '\\"')


def _osascript(script: str) -> str:
    r = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True, text=True, timeout=15,
    )
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or f"osascript exit {r.returncode}")
    return r.stdout.strip()


def open_app(name: str) -> str:
    """Open a macOS application by name (must be a .app in /Applications)."""
    name = (name or "").strip()
    if not name:
        return "No application name provided."
    if "/" in name or ".." in name:
        return f"Invalid application name: {name}"
    subprocess.run(["open", "-a", name], check=True, timeout=10)
    log.info("open_app name=%s", name)
    return f"Opened {name}."


def get_volume() -> str:
    """Get the current output volume (0-100)."""
    vol = _osascript("output volume of (get volume settings)")
    return f"Current volume: {vol}"


def set_volume(level: int) -> str:
    """Set the output volume (0-100)."""
    level = max(0, min(100, int(level)))
    _osascript(f"set volume output volume {level}")
    log.info("set_volume level=%d", level)
    return f"Volume set to {level}."


def toggle_dark_mode() -> str:
    """Toggle macOS dark/light mode."""
    script = (
        'tell application "System Events" to tell appearance preferences '
        'to set dark mode to not dark mode'
    )
    _osascript(script)
    current = _osascript(
        'tell application "System Events" to get dark mode of appearance preferences'
    )
    mode = "Dark" if current == "true" else "Light"
    log.info("toggle_dark_mode now=%s", mode)
    return f"Switched to {mode} mode."


def set_brightness(level: int) -> str:
    """Set display brightness (0-100) via brightness CLI."""
    level = max(0, min(100, int(level)))
    fraction = level / 100.0
    try:
        subprocess.run(
            ["brightness", str(fraction)],
            capture_output=True, timeout=5, check=True,
        )
    except (FileNotFoundError, subprocess.CalledProcessError):
        _osascript(
            f'tell application "System Events" to tell appearance preferences '
            f'to set display brightness to {fraction}'
        )
    log.info("set_brightness level=%d", level)
    return f"Brightness set to {level}%."


def send_notification(title: str, body: str = "") -> str:
    """Show a macOS notification."""
    safe_title = _sanitize_applescript_str(title)
    safe_body = _sanitize_applescript_str(body)
    subtitle = f' subtitle "{safe_body}"' if safe_body else ""
    _osascript(f'display notification "{safe_body}" with title "{safe_title}"{subtitle}')
    log.info("send_notification title=%r", title)
    return f"Notification sent: {title}"


def take_screenshot(filename: str = "") -> str:
    """Capture a screenshot to Desktop."""
    if not filename:
        filename = f"spidy_screenshot_{int(time.time())}.png"
    safe = "".join(c for c in filename if c.isalnum() or c in "._- ")
    if not safe:
        safe = f"spidy_screenshot_{int(time.time())}.png"
    dest = Path.home() / "Desktop" / safe
    subprocess.run(["screencapture", "-x", str(dest)], check=True, timeout=10)
    log.info("take_screenshot dest=%s", dest)
    return f"Screenshot saved to {dest}"


TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "open_app",
            "description": "Open a macOS application by name (e.g. Safari, Spotify). Path traversal is blocked.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Application name, e.g. Safari, Spotify."}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_volume",
            "description": "Get the current macOS output volume level.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_volume",
            "description": "Set the macOS output volume (0-100).",
            "parameters": {
                "type": "object",
                "properties": {"level": {"type": "integer", "description": "Volume 0-100."}},
                "required": ["level"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "toggle_dark_mode",
            "description": "Toggle macOS between dark and light mode.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_brightness",
            "description": "Set the display brightness (0-100).",
            "parameters": {
                "type": "object",
                "properties": {"level": {"type": "integer", "description": "Brightness 0-100."}},
                "required": ["level"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "send_notification",
            "description": "Display a macOS notification.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "body": {"type": "string", "description": "Optional subtitle text."},
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "take_screenshot",
            "description": "Capture a screenshot and save to Desktop.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string", "description": "Optional filename. Defaults to timestamped name."},
                },
            },
        },
    },
]

DISPATCH = {
    "open_app": open_app,
    "get_volume": get_volume,
    "set_volume": set_volume,
    "toggle_dark_mode": toggle_dark_mode,
    "set_brightness": set_brightness,
    "send_notification": send_notification,
    "take_screenshot": take_screenshot,
}
