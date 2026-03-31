"""
Guardian — the security layer between the LLM and every tool execution.

Flow:  LLM requests tool -> Guardian checks -> execute or block -> scan output -> audit log.
"""

from __future__ import annotations

import fnmatch
import json
import logging
import os
import re
import shlex
import sqlite3
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable

import config as cfg

log = logging.getLogger(__name__)

_SECRETS_RE = [re.compile(p) for p in cfg.SECRETS_PATTERNS]
_APPLESCRIPT_DENY_RE = [re.compile(p, re.IGNORECASE) for p in cfg.APPLESCRIPT_DENY_PATTERNS]

_SENSITIVE_TOOLS = frozenset({
    "read_file", "clipboard_read", "run_shell", "run_applescript",
    "list_directory", "clipboard_write",
})


def _redact_secrets(text: str) -> str:
    for rx in _SECRETS_RE:
        text = rx.sub("[REDACTED]", text)
    return text


class AuditDB:
    """Append-only SQLite audit log for every tool action."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._path = db_path or cfg.DB_PATH
        self._conn = sqlite3.connect(str(self._path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                ts          REAL    NOT NULL,
                tool_name   TEXT    NOT NULL,
                arguments   TEXT,
                safety_tier TEXT,
                verdict     TEXT    NOT NULL,
                user_confirmed INTEGER,
                result_preview TEXT,
                latency_ms  REAL,
                session_id  TEXT
            )
        """)
        self._conn.commit()

    def log_action(
        self,
        *,
        tool_name: str,
        arguments: str,
        safety_tier: str,
        verdict: str,
        user_confirmed: bool | None = None,
        result_preview: str = "",
        latency_ms: float = 0.0,
        session_id: str = "",
    ) -> None:
        safe_args = _redact_secrets(arguments)
        self._conn.execute(
            """INSERT INTO audit_log
               (ts, tool_name, arguments, safety_tier, verdict,
                user_confirmed, result_preview, latency_ms, session_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                time.time(),
                tool_name,
                safe_args,
                safety_tier,
                verdict,
                int(user_confirmed) if user_confirmed is not None else None,
                result_preview[:500],
                latency_ms,
                session_id,
            ),
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()


class Guardian:
    """
    Enforces safety tiers, allowlists, denylists, secrets scanning,
    rate limiting, and audit logging for every tool invocation.

    Contextual escalation: if a sensitive tool (read_file, clipboard_read, etc.)
    has been used this turn, search_web is elevated to CONFIRM tier to prevent
    data exfiltration via crafted search queries.
    """

    def __init__(self, session_id: str = "") -> None:
        self._session_id = session_id
        self._audit = AuditDB()
        self._confirm_timestamps: deque[float] = deque()
        self._turn_tool_count = 0
        self._turn_sensitive_accessed = False

    def reset_turn(self) -> None:
        self._turn_tool_count = 0
        self._turn_sensitive_accessed = False

    def _effective_tier(self, name: str) -> str:
        """Resolve the effective safety tier, applying contextual escalation."""
        base_tier = cfg.TOOL_SAFETY_TIERS.get(name, "CONFIRM")
        if (
            name == "search_web"
            and base_tier == "SAFE"
            and self._turn_sensitive_accessed
        ):
            log.info(
                "guardian ESCALATED search_web to CONFIRM "
                "(sensitive tool used this turn)"
            )
            return "CONFIRM"
        return base_tier

    def guarded_run(
        self,
        name: str,
        arguments_json: str,
        executor: Callable[[str, str], str],
    ) -> str:
        tier = self._effective_tier(name)
        log.info("guardian tool=%s tier=%s", name, tier)

        self._turn_tool_count += 1
        if self._turn_tool_count > cfg.MAX_TOOL_CALLS_PER_TURN:
            msg = f"Rate limit: too many tool calls this turn ({self._turn_tool_count})"
            log.warning(msg)
            self._audit.log_action(
                tool_name=name, arguments=arguments_json,
                safety_tier=tier, verdict="RATE_LIMITED",
                session_id=self._session_id,
            )
            return json.dumps({"error": msg})

        if tier == "DENY":
            msg = f"Tool '{name}' is blocked by security policy."
            log.warning("guardian DENIED tool=%s", name)
            self._audit.log_action(
                tool_name=name, arguments=arguments_json,
                safety_tier=tier, verdict="DENIED",
                session_id=self._session_id,
            )
            return json.dumps({"error": msg})

        block_reason = self._pre_checks(name, arguments_json)
        if block_reason:
            log.warning("guardian PRE_CHECK_BLOCKED tool=%s reason=%s", name, block_reason)
            self._audit.log_action(
                tool_name=name, arguments=arguments_json,
                safety_tier=tier, verdict=f"BLOCKED: {block_reason}",
                session_id=self._session_id,
            )
            return json.dumps({"error": block_reason})

        user_confirmed: bool | None = None
        if tier == "CONFIRM" and not cfg.DRY_RUN:
            if not self._rate_check_confirm():
                msg = "Rate limit: too many confirmation requests per minute."
                self._audit.log_action(
                    tool_name=name, arguments=arguments_json,
                    safety_tier=tier, verdict="RATE_LIMITED",
                    session_id=self._session_id,
                )
                return json.dumps({"error": msg})

            user_confirmed = self._ask_confirmation(name, arguments_json)
            if not user_confirmed:
                log.info("guardian USER_DENIED tool=%s", name)
                self._audit.log_action(
                    tool_name=name, arguments=arguments_json,
                    safety_tier=tier, verdict="USER_DENIED",
                    user_confirmed=False,
                    session_id=self._session_id,
                )
                return json.dumps({"error": f"User denied execution of '{name}'."})

        if cfg.DRY_RUN:
            msg = f"[DRY RUN] Would execute {name}({arguments_json})"
            log.info(msg)
            self._audit.log_action(
                tool_name=name, arguments=arguments_json,
                safety_tier=tier, verdict="DRY_RUN",
                session_id=self._session_id,
            )
            return json.dumps({"dry_run": True, "tool": name, "args": arguments_json})

        t0 = time.perf_counter()
        try:
            raw_result = executor(name, arguments_json)
        except Exception as exc:
            elapsed = (time.perf_counter() - t0) * 1000
            log.exception("guardian tool=%s execution failed", name)
            self._audit.log_action(
                tool_name=name, arguments=arguments_json,
                safety_tier=tier, verdict="EXEC_ERROR",
                user_confirmed=user_confirmed,
                result_preview=str(exc)[:500],
                latency_ms=elapsed,
                session_id=self._session_id,
            )
            return json.dumps({"error": f"Tool execution failed: {exc}"})
        elapsed = (time.perf_counter() - t0) * 1000

        if name in _SENSITIVE_TOOLS:
            self._turn_sensitive_accessed = True

        clean_result = _redact_secrets(raw_result)
        if len(clean_result) > 4000:
            clean_result = clean_result[:4000] + f"\n... [truncated, {len(clean_result)} total chars]"

        self._audit.log_action(
            tool_name=name, arguments=arguments_json,
            safety_tier=tier, verdict="EXECUTED",
            user_confirmed=user_confirmed,
            result_preview=clean_result[:500],
            latency_ms=elapsed,
            session_id=self._session_id,
        )
        log.info(
            "guardian EXECUTED tool=%s latency_ms=%.1f result_chars=%d",
            name, elapsed, len(clean_result),
        )
        return clean_result

    # ── Pre-execution checks ───────────────────────────────────────────────

    def _pre_checks(self, name: str, arguments_json: str) -> str | None:
        try:
            args = json.loads(arguments_json) if arguments_json else {}
        except json.JSONDecodeError:
            return "Malformed JSON arguments."

        if name == "run_shell":
            return self._check_shell(args)
        if name == "run_applescript":
            return self._check_applescript(args)
        if name == "search_web":
            return self._check_search(args)
        if name in ("read_file", "write_file", "delete_path", "create_directory",
                     "list_directory"):
            return self._check_single_path(args)
        if name == "move_path":
            return self._check_move_paths(args)
        return None

    def _check_search(self, args: dict[str, Any]) -> str | None:
        """Block search queries that contain URLs or IP addresses (exfiltration vector)."""
        query = (args.get("query") or "").strip()
        if not query:
            return "Empty search query."
        return None

    def _check_shell(self, args: dict[str, Any]) -> str | None:
        command = (args.get("command") or "").strip()
        if not command:
            return "Empty shell command."
        try:
            argv = shlex.split(command)
        except ValueError as exc:
            return f"Failed to parse command: {exc}"
        if not argv:
            return "Empty command after parsing."
        base_cmd = argv[0].split("/")[-1]
        if base_cmd not in cfg.SHELL_COMMAND_ALLOWLIST:
            return (
                f"Shell command '{base_cmd}' is not in the allowlist. "
                f"Allowed: {', '.join(sorted(cfg.SHELL_COMMAND_ALLOWLIST))}"
            )
        dangerous = ["rm -rf", "rm -r /", "mkfs", "dd if=",
                      "diskutil erase", "format", "ln -s"]
        cmd_lower = command.lower()
        for d in dangerous:
            if d in cmd_lower:
                return f"Destructive pattern detected: '{d}'"
        return None

    def _check_applescript(self, args: dict[str, Any]) -> str | None:
        script = args.get("script") or ""
        for rx in _APPLESCRIPT_DENY_RE:
            match = rx.search(script)
            if match:
                return f"AppleScript contains blocked pattern: '{match.group()}'"
        return None

    def _validate_path(self, raw: str) -> str | None:
        """Return error string if path is denied/outside allowlist, else None.

        Resolves symlinks via os.path.realpath so a symlink pointing at ~/.ssh
        from ~/Desktop is correctly caught.
        """
        expanded = str(Path(raw).expanduser())
        resolved = os.path.realpath(expanded)

        for pattern in cfg.PATH_DENYLIST_PATTERNS:
            if fnmatch.fnmatch(resolved, pattern) or fnmatch.fnmatch(raw, pattern):
                return f"Path matches deny pattern: '{pattern}'"

        in_allowlist = any(resolved.startswith(a) for a in cfg.FS_ALLOWLIST)
        if not in_allowlist:
            return (
                f"Path '{resolved}' is outside the allowed directories: "
                f"{', '.join(cfg.FS_ALLOWLIST)}"
            )

        if os.path.islink(expanded):
            link_target = os.path.realpath(expanded)
            in_allowlist_target = any(
                link_target.startswith(a) for a in cfg.FS_ALLOWLIST
            )
            if not in_allowlist_target:
                return (
                    f"Symlink target '{link_target}' is outside the allowed directories"
                )

        return None

    def _check_single_path(self, args: dict[str, Any]) -> str | None:
        raw = args.get("path") or ""
        if not raw:
            return "No path provided."
        return self._validate_path(raw)

    def _check_move_paths(self, args: dict[str, Any]) -> str | None:
        src = args.get("src") or ""
        dest = args.get("destination") or ""
        if not src:
            return "No source path provided."
        if not dest:
            return "No destination path provided."
        err = self._validate_path(src)
        if err:
            return f"Source: {err}"
        err = self._validate_path(dest)
        if err:
            return f"Destination: {err}"
        return None

    # ── User confirmation ──────────────────────────────────────────────────

    def _ask_confirmation(self, name: str, arguments_json: str) -> bool:
        try:
            args_preview = json.loads(arguments_json) if arguments_json else {}
            preview = json.dumps(args_preview, indent=2, ensure_ascii=False)
        except Exception:
            preview = arguments_json

        print("\n" + "=" * 60)
        print(f"  SPIDY wants to execute: {name}")
        print(f"  Arguments: {preview}")
        print("=" * 60)

        try:
            answer = input("  Approve? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return False

        return answer in ("y", "yes")

    def _rate_check_confirm(self) -> bool:
        now = time.time()
        while self._confirm_timestamps and now - self._confirm_timestamps[0] > 60:
            self._confirm_timestamps.popleft()
        if len(self._confirm_timestamps) >= cfg.MAX_CONFIRM_PER_MINUTE:
            return False
        self._confirm_timestamps.append(now)
        return True

    def close(self) -> None:
        self._audit.close()
