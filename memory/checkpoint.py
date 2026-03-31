"""
Checkpoint manager — save / load / list conversation snapshots in SQLite.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from pathlib import Path
from typing import Any

import config as cfg

log = logging.getLogger(__name__)


class CheckpointManager:
    def __init__(self, db_path: Path | None = None) -> None:
        self._path = db_path or cfg.DB_PATH
        self._conn = sqlite3.connect(str(self._path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS checkpoints (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id  TEXT    NOT NULL,
                label       TEXT    DEFAULT '',
                messages    TEXT    NOT NULL,
                turn_count  INTEGER NOT NULL,
                created_at  REAL    NOT NULL
            )
        """)
        self._conn.commit()

    def save(
        self,
        session_id: str,
        messages: list[dict[str, Any]],
        turn_count: int,
        label: str = "",
    ) -> int:
        now = time.time()
        cur = self._conn.execute(
            "INSERT INTO checkpoints (session_id, label, messages, turn_count, created_at) VALUES (?, ?, ?, ?, ?)",
            (session_id, label, json.dumps(messages, ensure_ascii=False), turn_count, now),
        )
        self._conn.commit()
        cp_id = cur.lastrowid
        log.info(
            "checkpoint saved id=%d session=%s turn=%d label=%r",
            cp_id, session_id, turn_count, label,
        )
        return cp_id

    def load(self, checkpoint_id: int) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT id, session_id, label, messages, turn_count, created_at FROM checkpoints WHERE id=?",
            (checkpoint_id,),
        ).fetchone()
        if not row:
            log.warning("checkpoint id=%d not found", checkpoint_id)
            return None
        return {
            "id": row[0],
            "session_id": row[1],
            "label": row[2],
            "messages": json.loads(row[3]),
            "turn_count": row[4],
            "created_at": row[5],
        }

    def load_latest(self, session_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT id, session_id, label, messages, turn_count, created_at "
            "FROM checkpoints WHERE session_id=? ORDER BY created_at DESC LIMIT 1",
            (session_id,),
        ).fetchone()
        if not row:
            return None
        return {
            "id": row[0],
            "session_id": row[1],
            "label": row[2],
            "messages": json.loads(row[3]),
            "turn_count": row[4],
            "created_at": row[5],
        }

    def list_checkpoints(self, session_id: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        if session_id:
            rows = self._conn.execute(
                "SELECT id, session_id, label, turn_count, created_at "
                "FROM checkpoints WHERE session_id=? ORDER BY created_at DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT id, session_id, label, turn_count, created_at "
                "FROM checkpoints ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {"id": r[0], "session_id": r[1], "label": r[2], "turn_count": r[3], "created_at": r[4]}
            for r in rows
        ]

    def close(self) -> None:
        self._conn.close()
