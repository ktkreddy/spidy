"""
Long-term memory — persists facts and preferences across sessions.

Uses SQLite with FTS5 (full-text search) for fast keyword/phrase matching.
Zero external dependencies — FTS5 is built into Python's sqlite3 module.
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


class LongTermMemory:
    """
    Single-store long-term memory using SQLite + FTS5.

    Tables:
      - `facts`:     id, text, metadata (JSON), created_at, deleted
      - `facts_fts`: FTS5 virtual table for full-text search over fact text
    """

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path or cfg.DB_PATH
        self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")

        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS facts (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                text        TEXT    NOT NULL,
                metadata    TEXT    DEFAULT '{}',
                created_at  REAL    NOT NULL,
                deleted     INTEGER DEFAULT 0
            )
        """)

        self._conn.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts
            USING fts5(text, content='facts', content_rowid='id')
        """)

        self._conn.execute("""
            CREATE TRIGGER IF NOT EXISTS facts_ai AFTER INSERT ON facts BEGIN
                INSERT INTO facts_fts(rowid, text) VALUES (new.id, new.text);
            END
        """)
        self._conn.execute("""
            CREATE TRIGGER IF NOT EXISTS facts_ad AFTER DELETE ON facts BEGIN
                INSERT INTO facts_fts(facts_fts, rowid, text) VALUES ('delete', old.id, old.text);
            END
        """)
        self._conn.execute("""
            CREATE TRIGGER IF NOT EXISTS facts_au AFTER UPDATE ON facts BEGIN
                INSERT INTO facts_fts(facts_fts, rowid, text) VALUES ('delete', old.id, old.text);
                INSERT INTO facts_fts(rowid, text) VALUES (new.id, new.text);
            END
        """)
        self._conn.commit()
        log.info("LongTermMemory ready (SQLite FTS5) db=%s", self._db_path)

    def remember(self, text: str, metadata: dict[str, Any] | None = None) -> int:
        """Store a fact. Returns the fact ID."""
        t0 = time.perf_counter()
        meta_json = json.dumps(metadata or {})
        now = time.time()

        cur = self._conn.execute(
            "INSERT INTO facts (text, metadata, created_at) VALUES (?, ?, ?)",
            (text, meta_json, now),
        )
        self._conn.commit()
        fact_id = cur.lastrowid

        elapsed = (time.perf_counter() - t0) * 1000
        log.info("long_term remember fact_id=%d latency_ms=%.1f text=%r", fact_id, elapsed, text[:120])
        return fact_id

    def recall(self, query: str, n_results: int = 5) -> list[dict[str, Any]]:
        """
        Search memory using FTS5 full-text search.

        Tries FTS5 MATCH first (handles phrases, prefix queries, boolean ops).
        Falls back to LIKE if the query has no FTS-matchable tokens.
        """
        t0 = time.perf_counter()
        query = (query or "").strip()
        if not query:
            return []

        fts_query = " OR ".join(
            f'"{word}"' for word in query.split() if word
        )

        try:
            rows = self._conn.execute(
                """
                SELECT f.id, f.text, rank
                FROM facts_fts fts
                JOIN facts f ON f.id = fts.rowid
                WHERE facts_fts MATCH ? AND f.deleted = 0
                ORDER BY rank
                LIMIT ?
                """,
                (fts_query, n_results),
            ).fetchall()
        except sqlite3.OperationalError:
            rows = []

        if rows:
            elapsed = (time.perf_counter() - t0) * 1000
            log.info("long_term recall(fts5) query=%r results=%d latency_ms=%.1f", query, len(rows), elapsed)
            return [{"id": r[0], "text": r[1], "rank": r[2]} for r in rows]

        rows = self._conn.execute(
            "SELECT id, text FROM facts WHERE deleted=0 AND text LIKE ? ORDER BY created_at DESC LIMIT ?",
            (f"%{query}%", n_results),
        ).fetchall()
        elapsed = (time.perf_counter() - t0) * 1000
        log.info("long_term recall(like-fallback) query=%r results=%d latency_ms=%.1f", query, len(rows), elapsed)
        return [{"id": r[0], "text": r[1]} for r in rows]

    def list_all(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT id, text, created_at FROM facts WHERE deleted=0 ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [{"id": r[0], "text": r[1], "created_at": r[2]} for r in rows]

    def delete(self, fact_id: int) -> None:
        self._conn.execute("UPDATE facts SET deleted=1 WHERE id=?", (fact_id,))
        self._conn.commit()
        log.info("long_term soft-deleted fact_id=%d", fact_id)

    def close(self) -> None:
        self._conn.close()
