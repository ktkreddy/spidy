"""Sandboxed shell command execution (allowlisted by Guardian, shell=False)."""

from __future__ import annotations

import logging
import shlex
import subprocess

import config as cfg

log = logging.getLogger(__name__)

SHELL_TIMEOUT = 5


def run_shell(command: str) -> str:
    """
    Parse the command with shlex.split() and execute with shell=False.
    The base command (argv[0]) must exactly match the strict allowlist.
    """
    command = (command or "").strip()
    if not command:
        return '{"error": "Empty shell command."}'

    try:
        argv = shlex.split(command)
    except ValueError as exc:
        return f'{{"error": "Failed to parse command: {exc}"}}'

    if not argv:
        return '{"error": "Empty shell command after parsing."}'

    base_cmd = argv[0].split("/")[-1]

    if base_cmd not in cfg.SHELL_COMMAND_ALLOWLIST:
        return (
            f'{{"error": "Command \'{base_cmd}\' is not in the allowlist. '
            f"Allowed: {', '.join(sorted(cfg.SHELL_COMMAND_ALLOWLIST))}\"}}"
        )

    try:
        r = subprocess.run(
            argv,
            shell=False,
            capture_output=True,
            text=True,
            timeout=SHELL_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        log.warning("run_shell timed out after %ds command=%r", SHELL_TIMEOUT, command)
        return f'{{"error": "Command timed out after {SHELL_TIMEOUT} seconds."}}'
    except FileNotFoundError:
        return f'{{"error": "Command not found: {base_cmd}"}}'

    output = (r.stdout + r.stderr).strip()
    log.info("run_shell command=%r exit=%d chars=%d", argv, r.returncode, len(output))
    if r.returncode != 0:
        return f"Exit code {r.returncode}\n{output}"
    return output if output else "(no output)"


TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "run_shell",
            "description": (
                "Run a shell command on macOS. Only allowlisted commands are permitted "
                "(e.g. ls, df, uptime, ping, brew, system_profiler). "
                "Destructive and chained commands are blocked. 5-second timeout."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "The shell command to run."},
                },
                "required": ["command"],
            },
        },
    }
]

DISPATCH = {"run_shell": run_shell}
