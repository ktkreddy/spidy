"""
Async event pub/sub for real-time UI streaming.

Two emit paths:
  - emit(event)      — async, used from async code (server, spidy_core)
  - emit_sync(event) — non-async, safe to call from loop.call_soon_threadsafe()
                        (used by STT thread bridge)
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

log = logging.getLogger(__name__)

EventDict = dict[str, Any]


class EventBus:
    def __init__(self) -> None:
        self._subscribers: list[asyncio.Queue[EventDict]] = []
        self._lock = asyncio.Lock()

    async def subscribe(self) -> asyncio.Queue[EventDict]:
        q: asyncio.Queue[EventDict] = asyncio.Queue(maxsize=256)
        async with self._lock:
            self._subscribers.append(q)
        log.debug("event_bus subscriber added, total=%d", len(self._subscribers))
        return q

    async def unsubscribe(self, q: asyncio.Queue[EventDict]) -> None:
        async with self._lock:
            try:
                self._subscribers.remove(q)
            except ValueError:
                pass
        log.debug("event_bus subscriber removed, total=%d", len(self._subscribers))

    async def emit(self, event: EventDict) -> None:
        if "ts" not in event:
            event["ts"] = time.time()
        async with self._lock:
            subs = list(self._subscribers)
        for q in subs:
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                log.warning("event_bus queue full, dropping type=%s", event.get("type"))

    def emit_sync(self, event: EventDict) -> None:
        """Non-async emit for loop.call_soon_threadsafe().

        MUST be called on the event loop thread (via call_soon_threadsafe).
        """
        if "ts" not in event:
            event["ts"] = time.time()
        for q in self._subscribers:
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                log.warning("event_bus queue full (sync), dropping type=%s", event.get("type"))
