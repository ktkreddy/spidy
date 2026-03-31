#!/usr/bin/env python3
"""
Spidy v2 Web UI — FastAPI server with WebSocket streaming and REST API.

Run:
  python server.py                   # serves on http://localhost:8000
  python server.py --port 3000       # custom port
  python server.py --no-voice        # skip microphone/hotkey (text-only mode)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import config as cfg
from event_bus import EventBus
from spidy_core import SpidyCore

log = logging.getLogger(__name__)

bus = EventBus()
core = SpidyCore(bus)
_no_voice = False

UI_DIR = Path(__file__).parent / "ui" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    log.info("Starting Spidy server session=%s", core.session_id)

    loop_task = asyncio.create_task(core.run_loop())

    if not _no_voice:
        try:
            await core.start_stt()
        except Exception:
            log.warning("STT unavailable (run with --no-voice for text-only mode)")

    yield

    core.cancellation_token.set()
    loop_task.cancel()
    core.shutdown()
    log.info("Spidy server shutdown complete")


app = FastAPI(title="Spidy", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s.%(msecs)03d %(levelname)s [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        force=True,
    )


# ── WebSocket ──────────────────────────────────────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    core.cancellation_token.clear()
    queue = await bus.subscribe()
    log.info("WebSocket client connected")

    send_task: asyncio.Task | None = None

    async def send_events() -> None:
        try:
            while True:
                event = await queue.get()
                await ws.send_json(event)
        except (WebSocketDisconnect, RuntimeError):
            pass

    try:
        send_task = asyncio.create_task(send_events())

        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue

            msg_type = msg.get("type")

            if msg_type == "user_message":
                text = msg.get("text", "").strip()
                if text:
                    try:
                        from text_to_speech import interrupt as tts_interrupt
                        tts_interrupt()
                    except Exception:
                        pass
                    await bus.emit({"type": "stt_done", "data": {"text": text, "source": "ui"}})
                    await core.submit_text(text)

            elif msg_type == "confirm_response":
                approved = msg.get("approved", False)
                core.resolve_confirm(approved)

    except WebSocketDisconnect:
        log.info("WebSocket client disconnected")
        core.cancellation_token.set()
        core.resolve_confirm(False)
    finally:
        if send_task:
            send_task.cancel()
        await bus.unsubscribe(queue)


# ── REST API ───────────────────────────────────────────────────────────────────

@app.get("/api/session")
async def get_session() -> JSONResponse:
    return JSONResponse(core.session_info())


@app.put("/api/session/mode")
async def set_mode(body: dict[str, Any]) -> JSONResponse:
    mode = body.get("mode", "")
    try:
        core.approval_mode = mode
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    await bus.emit({"type": "mode_changed", "data": {"mode": mode}})
    return JSONResponse({"mode": mode})


@app.get("/api/tools/tiers")
async def get_tiers() -> JSONResponse:
    return JSONResponse(core.get_configured_tiers())


@app.put("/api/tools/tiers")
async def set_tiers(body: dict[str, str]) -> JSONResponse:
    try:
        core.set_tier_overrides(body)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse(core.get_configured_tiers())


@app.post("/api/tools/tiers/reset")
async def reset_tiers() -> JSONResponse:
    core.reset_tier_overrides()
    return JSONResponse(core.get_configured_tiers())


@app.get("/api/memory")
async def get_memory(
    q: str = Query("", description="Search query"),
    limit: int = Query(50, ge=1, le=200),
) -> JSONResponse:
    if q.strip():
        results = core.ltm.recall(q, n_results=limit)
    else:
        results = core.ltm.list_all(limit=limit)
    return JSONResponse(results)


@app.delete("/api/memory/{fact_id}")
async def delete_memory(fact_id: int) -> JSONResponse:
    core.ltm.delete(fact_id)
    return JSONResponse({"deleted": fact_id})


@app.get("/api/audit")
async def get_audit(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    conn = sqlite3.connect(str(cfg.DB_PATH), check_same_thread=False)
    rows = conn.execute(
        "SELECT id, ts, tool_name, arguments, safety_tier, verdict, "
        "user_confirmed, result_preview, latency_ms, session_id "
        "FROM audit_log ORDER BY ts DESC LIMIT ? OFFSET ?",
        (limit, offset),
    ).fetchall()
    conn.close()
    columns = [
        "id", "ts", "tool_name", "arguments", "safety_tier", "verdict",
        "user_confirmed", "result_preview", "latency_ms", "session_id",
    ]
    return JSONResponse([dict(zip(columns, r)) for r in rows])


@app.get("/api/checkpoints")
async def get_checkpoints() -> JSONResponse:
    cps = core.cpm.list_checkpoints(limit=20)
    return JSONResponse(cps)


# ── Static files (React SPA) ──────────────────────────────────────────────────

if UI_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=UI_DIR / "assets"), name="assets")

    @app.get("/{path:path}")
    async def serve_spa(path: str) -> FileResponse:
        file_path = UI_DIR / path
        if file_path.is_file():
            return FileResponse(file_path)
        return FileResponse(UI_DIR / "index.html")
else:
    @app.get("/")
    async def no_ui() -> JSONResponse:
        return JSONResponse({
            "status": "running",
            "message": "Spidy API is running. Build the UI with: cd ui && npm run build",
            "session": core.session_info(),
        })


def main() -> None:
    import uvicorn

    parser = argparse.ArgumentParser(description="Spidy Web UI server")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--no-voice", action="store_true",
                        help="Skip microphone/hotkey (text-only mode)")
    args = parser.parse_args()

    global _no_voice
    _no_voice = args.no_voice

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
