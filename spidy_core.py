"""
Async orchestration wrapper — runs the Spidy pipeline and emits events.

This replaces main.py's blocking loop with an async version that integrates
with FastAPI's event loop, emits events to the UI via EventBus, and supports
cancellation tokens for graceful WebSocket disconnect handling.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any

import config as cfg
from event_bus import EventBus
from llm_engine import LLMEngine
from memory.checkpoint import CheckpointManager
from memory.long_term import LongTermMemory
from memory.short_term import ShortTermMemory
from tools import openai_tool_definitions, run_tool_call
from tools.memory_tools import set_long_term_memory

log = logging.getLogger(__name__)

CONFIRM_TIMEOUT = 30


class SpidyCore:
    """Async orchestration engine with event emission and human-in-the-loop."""

    def __init__(self, bus: EventBus, session_id: str | None = None) -> None:
        self.bus = bus
        self.session_id = session_id or uuid.uuid4().hex[:12]
        self.cancellation_token = asyncio.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._input_queue: asyncio.Queue[str] = asyncio.Queue()
        self._confirm_event: asyncio.Event | None = None
        self._confirm_response: bool = False
        self._approval_mode: str = "supervised"
        self._tier_overrides: dict[str, str] = {}
        self._started_at = time.time()

        cfg.ensure_data_dir()
        self.llm = LLMEngine()
        self.stm = ShortTermMemory()
        self.ltm = LongTermMemory()
        self.cpm = CheckpointManager()
        self.stt: Any = None
        self.tools = openai_tool_definitions()
        self.turn = 0

        set_long_term_memory(self.ltm)

        self._default_tiers = dict(cfg.TOOL_SAFETY_TIERS)

    @property
    def approval_mode(self) -> str:
        return self._approval_mode

    @approval_mode.setter
    def approval_mode(self, mode: str) -> None:
        if mode not in ("supervised", "standard"):
            raise ValueError(f"Invalid mode: {mode}")
        self._approval_mode = mode
        log.info("approval_mode changed to %s", mode)

    def get_configured_tiers(self) -> dict[str, str]:
        """Base tiers with user overrides applied — ignores supervised mode."""
        tiers = dict(self._default_tiers)
        tiers.update(self._tier_overrides)
        return tiers

    def get_effective_tiers(self) -> dict[str, str]:
        """Tiers as actually enforced at runtime (supervised mode may promote to CONFIRM)."""
        tiers = self.get_configured_tiers()
        if self._approval_mode == "supervised":
            for name in tiers:
                if tiers[name] != "DENY":
                    tiers[name] = "CONFIRM"
        return tiers

    def set_tier_overrides(self, overrides: dict[str, str]) -> None:
        for v in overrides.values():
            if v not in ("SAFE", "CONFIRM", "DENY"):
                raise ValueError(f"Invalid tier: {v}")
        self._tier_overrides.update(overrides)

    def reset_tier_overrides(self) -> None:
        self._tier_overrides.clear()

    def _effective_tier(self, name: str) -> str:
        tiers = self.get_effective_tiers()
        return tiers.get(name, "CONFIRM")

    async def submit_text(self, text: str) -> None:
        await self._input_queue.put(text)

    def resolve_confirm(self, approved: bool) -> None:
        self._confirm_response = approved
        if self._confirm_event:
            self._confirm_event.set()

    async def _emit(self, event_type: str, data: dict[str, Any] | None = None) -> None:
        await self.bus.emit({"type": event_type, "data": data or {}})

    def _is_cancelled(self) -> bool:
        return self.cancellation_token.is_set()

    async def _wait_for_input(self) -> str | None:
        """Wait for text from UI or voice from STT thread."""
        while not self._is_cancelled():
            try:
                text = await asyncio.wait_for(self._input_queue.get(), timeout=0.5)
                return text
            except asyncio.TimeoutError:
                continue
        return None

    async def _ask_confirmation_async(self, name: str, arguments_json: str) -> bool:
        self._confirm_event = asyncio.Event()
        self._confirm_response = False

        try:
            args_preview = json.loads(arguments_json) if arguments_json else {}
        except Exception:
            args_preview = {"raw": arguments_json}

        expires_at = time.time() + CONFIRM_TIMEOUT
        await self._emit("confirm_request", {
            "tool": name,
            "args": args_preview,
            "tier": self._effective_tier(name),
            "expires_at": expires_at,
        })

        try:
            await asyncio.wait_for(self._confirm_event.wait(), timeout=CONFIRM_TIMEOUT)
            approved = self._confirm_response
        except asyncio.TimeoutError:
            approved = False

        await self._emit("confirm_response", {
            "tool": name,
            "approved": approved,
        })

        self._confirm_event = None
        return approved

    async def _guarded_tool_runner(self, name: str, arguments_json: str) -> str:
        """Guardian-like tool execution with async confirmation via UI."""
        tier = self._effective_tier(name)
        await self._emit("tool_call", {
            "tool": name,
            "args": arguments_json,
            "tier": tier,
        })

        if tier == "DENY":
            result = json.dumps({"error": f"Tool '{name}' is blocked by security policy."})
            await self._emit("guardian_decision", {"tool": name, "verdict": "DENIED", "tier": tier})
            return result

        from guardian import Guardian
        temp_guardian = Guardian.__new__(Guardian)
        block_reason = Guardian._pre_checks(temp_guardian, name, arguments_json)
        if block_reason:
            result = json.dumps({"error": block_reason})
            await self._emit("guardian_decision", {
                "tool": name, "verdict": f"BLOCKED: {block_reason}", "tier": tier,
            })
            return result

        if tier == "CONFIRM":
            await self._emit("guardian_decision", {
                "tool": name, "verdict": "AWAITING_APPROVAL", "tier": tier,
            })
            approved = await self._ask_confirmation_async(name, arguments_json)
            if not approved:
                return json.dumps({"error": f"User denied execution of '{name}'."})

        await self._emit("guardian_decision", {"tool": name, "verdict": "EXECUTING", "tier": tier})

        t0 = time.perf_counter()
        try:
            raw_result = run_tool_call(name, arguments_json)
        except Exception as exc:
            elapsed = (time.perf_counter() - t0) * 1000
            await self._emit("tool_result", {
                "tool": name, "error": str(exc), "latency_ms": round(elapsed, 1),
            })
            return json.dumps({"error": f"Tool execution failed: {exc}"})

        elapsed = (time.perf_counter() - t0) * 1000
        preview = raw_result[:500] if raw_result else ""
        await self._emit("tool_result", {
            "tool": name,
            "result_preview": preview,
            "result_chars": len(raw_result),
            "latency_ms": round(elapsed, 1),
        })

        return raw_result

    async def _auto_recall(self, user_text: str) -> str:
        try:
            results = await asyncio.to_thread(self.ltm.recall, user_text, 3)
        except Exception:
            return ""
        if not results:
            return ""
        await self._emit("memory_recall", {"facts": [r["text"] for r in results]})
        lines = [f"- {r['text']}" for r in results]
        return "Relevant memories:\n" + "\n".join(lines)

    async def run_turn(self, user_text: str) -> str | None:
        """Execute a single conversation turn. Returns assistant reply or None."""
        if self._is_cancelled():
            return None

        self.turn += 1
        t_turn = time.perf_counter()

        memory_context = await self._auto_recall(user_text)

        self.stm.add_user(user_text)
        messages = self.stm.build_prompt()
        if memory_context:
            messages.insert(1, {"role": "system", "content": memory_context})

        if self._is_cancelled():
            return None

        await self._emit("llm_start", {"turn": self.turn})
        t_llm = time.perf_counter()

        def sync_tool_runner(name: str, args_json: str) -> str:
            future = asyncio.run_coroutine_threadsafe(
                self._guarded_tool_runner(name, args_json),
                self._loop,
            )
            return future.result(timeout=120)

        try:
            answer = await asyncio.to_thread(
                self.llm.chat_with_tools,
                messages,
                self.tools,
                sync_tool_runner,
                on_tool_messages=lambda msgs: self._persist_intermediate(msgs),
            )
        except Exception as exc:
            await self._emit("error", {"message": str(exc)})
            return None

        llm_ms = (time.perf_counter() - t_llm) * 1000
        await self._emit("llm_done", {
            "turn": self.turn,
            "answer": answer,
            "latency_ms": round(llm_ms, 1),
        })

        if answer:
            self.stm.add_assistant(answer)

            if self._is_cancelled():
                return answer

            await self._emit("tts_start", {})
            try:
                from text_to_speech import speak
                await asyncio.to_thread(speak, answer)
            except Exception:
                log.debug("TTS failed", exc_info=True)
            await self._emit("tts_done", {})

        if self.turn % cfg.AUTO_CHECKPOINT_EVERY == 0:
            await asyncio.to_thread(
                self.cpm.save,
                session_id=self.session_id,
                messages=self.stm.to_serializable(),
                turn_count=self.stm.turn_count,
                label=f"auto-turn-{self.turn}",
            )
            await self._emit("checkpoint_saved", {"turn": self.turn})

        total_ms = (time.perf_counter() - t_turn) * 1000
        log.info("turn=%d complete total_ms=%.1f", self.turn, total_ms)
        return answer

    def _persist_intermediate(self, msgs: list[dict[str, Any]]) -> None:
        for m in msgs:
            self.stm.add_raw(m)

    async def run_loop(self) -> None:
        """Main async loop — waits for input (text or voice) and processes turns."""
        self._loop = asyncio.get_running_loop()
        log.info("SpidyCore loop started session=%s", self.session_id)

        while True:
            if self._is_cancelled():
                await asyncio.sleep(0.5)
                continue

            user_text = await self._wait_for_input()
            if user_text is None:
                continue
            if not user_text.strip():
                continue

            await self.run_turn(user_text)

    async def start_stt(self) -> None:
        """Start the speech-to-text listener in a background thread."""
        from speech_to_text import SpeechToText

        self._loop = asyncio.get_running_loop()

        def _on_wake() -> None:
            self._loop.call_soon_threadsafe(
                self.bus.emit_sync,
                {"type": "wake_word_detected", "data": {}},
            )

        def _on_recording_done() -> None:
            self._loop.call_soon_threadsafe(
                self.bus.emit_sync,
                {"type": "wake_word_recording_done", "data": {}},
            )

        self.stt = SpeechToText(
            on_wake=_on_wake,
            on_recording_done=_on_recording_done,
        )

        def stt_loop() -> None:
            self.stt.start()
            while not self._is_cancelled():
                try:
                    text = self.stt.listen_once(timeout=5.0)
                    if text and text.strip():
                        self._loop.call_soon_threadsafe(
                            self.bus.emit_sync,
                            {"type": "stt_done", "data": {"text": text}},
                        )
                        self._loop.call_soon_threadsafe(
                            self._input_queue.put_nowait, text,
                        )
                except Exception:
                    log.debug("STT listen error", exc_info=True)

        asyncio.get_running_loop().run_in_executor(None, stt_loop)
        log.info("STT background listener started (wake_word=%s)", self.stt.wake_word_enabled)

    def session_info(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "turn_count": self.turn,
            "memory_turns": self.stm.turn_count,
            "approval_mode": self._approval_mode,
            "uptime_s": round(time.time() - self._started_at, 1),
            "model": cfg.OLLAMA_MODEL,
            "wake_word_enabled": self.stt.wake_word_enabled if self.stt else False,
        }

    def shutdown(self) -> None:
        self.cpm.save(
            session_id=self.session_id,
            messages=self.stm.to_serializable(),
            turn_count=self.stm.turn_count,
            label="shutdown",
        )
        if self.stt:
            self.stt.stop()
        self.ltm.close()
        self.cpm.close()
        log.info("SpidyCore shutdown complete")
