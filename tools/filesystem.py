"""File and directory management tools (path-restricted by Guardian)."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)


def _sanitize_applescript_str(s: str) -> str:
    """Sanitize for AppleScript double-quoted literals — strips control chars, escapes \\ and "."""
    cleaned = "".join(ch for ch in s if ch >= " " or ch == "\t")
    cleaned = cleaned.replace("\t", " ")
    return cleaned.replace("\\", "\\\\").replace('"', '\\"')


def list_directory(path: str) -> str:
    """List files and folders in a directory."""
    p = Path(path).expanduser()
    if not p.is_dir():
        return f"Not a directory: {p}"
    entries = sorted(p.iterdir())
    lines = []
    for e in entries[:100]:
        kind = "DIR " if e.is_dir() else "FILE"
        if e.is_file():
            size = e.stat().st_size
            lines.append(f"  {kind}  {e.name}  ({size:,} bytes)")
        else:
            lines.append(f"  {kind}  {e.name}/")
    header = f"Directory: {p}  ({len(entries)} items)"
    if len(entries) > 100:
        header += " [showing first 100]"
    return header + "\n" + "\n".join(lines)


def read_file(path: str) -> str:
    """Read a text file and return its contents (first 5000 chars)."""
    p = Path(os.path.realpath(Path(path).expanduser()))
    if not p.is_file():
        return f"File not found: {p}"
    text = p.read_text(errors="replace")
    if len(text) > 5000:
        text = text[:5000] + f"\n... [truncated, {len(text)} total chars]"
    log.info("read_file path=%s chars=%d", p, len(text))
    return text


def create_directory(path: str) -> str:
    """Create a directory (including parents)."""
    p = Path(path).expanduser()
    p.mkdir(parents=True, exist_ok=True)
    log.info("create_directory path=%s", p)
    return f"Directory created: {p}"


def write_file(path: str, content: str) -> str:
    """Write text content to a file (creates or overwrites)."""
    p = Path(os.path.realpath(Path(path).expanduser()))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    log.info("write_file path=%s chars=%d", p, len(content))
    return f"Written {len(content)} chars to {p}"


def move_path(src: str, destination: str) -> str:
    """Move/rename a file or directory."""
    s = Path(os.path.realpath(Path(src).expanduser()))
    d = Path(os.path.realpath(Path(destination).expanduser()))
    shutil.move(str(s), str(d))
    log.info("move_path %s → %s", s, d)
    return f"Moved {s} → {d}"


def delete_path(path: str) -> str:
    """Delete a file or empty directory (moves to Trash on macOS via Finder)."""
    p = Path(path).expanduser().resolve()
    safe_path = _sanitize_applescript_str(str(p))
    subprocess.run(
        ["osascript", "-e",
         f'tell application "Finder" to delete POSIX file "{safe_path}"'],
        check=True, capture_output=True, timeout=10,
    )
    log.info("delete_path (moved to trash) path=%s", p)
    return f"Moved to Trash: {p}"


TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "list_directory",
            "description": "List files and folders in a directory.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Directory path."}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a text file (first 5000 chars).",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "File path to read."}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_directory",
            "description": "Create a directory (including parent directories).",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Directory path to create."}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write text content to a file (creates or overwrites).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path."},
                    "content": {"type": "string", "description": "Text content to write."},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "move_path",
            "description": "Move or rename a file or directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "src": {"type": "string", "description": "Source path."},
                    "destination": {"type": "string", "description": "Destination path."},
                },
                "required": ["src", "destination"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_path",
            "description": "Delete a file or directory (moves to Trash, recoverable).",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Path to delete."}},
                "required": ["path"],
            },
        },
    },
]

DISPATCH = {
    "list_directory": list_directory,
    "read_file": read_file,
    "create_directory": create_directory,
    "write_file": write_file,
    "move_path": move_path,
    "delete_path": delete_path,
}
