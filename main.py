#!/usr/bin/env python3
"""
Spidy v2 — intelligent local voice assistant with memory, guardrails, and macOS control.

MLX Whisper -> Ollama (qwen3.5:9b) with tool calling -> Guardian -> macOS `say` (streamed).

Prerequisites:
  ollama pull qwen3.5:9b
  ollama serve

Usage:
  python main.py                          # fresh session
  python main.py --resume <session_id>    # resume from latest checkpoint
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
import uuid
from typing import Any

import config as cfg
from guardian import Guardian
from llm_engine import LLMEngine
from memory.checkpoint import CheckpointManager
from memory.long_term import LongTermMemory
from memory.short_term import ShortTermMemory
from speech_to_text import SpeechToText
from text_to_speech import speak
from tools import openai_tool_definitions, run_tool_call
from tools.memory_tools import set_long_term_memory

log = logging.getLogger("spidy.main")


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s.%(msecs)03d %(levelname)s [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        force=True,
    )


def _check_ollama(llm: LLMEngine) -> None:
    """Quick health check — ask Ollama for a 1-token reply."""
    try:
        llm.chat_with_tools(
            [{"role": "user", "content": "ping"}],
            tools=[],
            tool_runner=lambda n, a: "",
        )
        log.info("Ollama health check passed")
    except Exception as exc:
        log.error("Ollama unreachable: %s", exc)
        print(
            f"\n[ERROR] Cannot reach Ollama at {cfg.OLLAMA_BASE_URL}.\n"
            f"  Make sure `ollama serve` is running and model '{cfg.OLLAMA_MODEL}' is pulled.\n"
        )
        sys.exit(1)


def _persist_intermediate(stm: ShortTermMemory, msgs: list[dict[str, Any]]) -> None:
    """Callback passed to LLMEngine to save intermediate tool messages."""
    for m in msgs:
        stm.add_raw(m)


def _auto_recall(ltm: LongTermMemory, user_text: str) -> str:
    """Fetch relevant long-term memories and inject as context if any exist."""
    try:
        results = ltm.recall(user_text, n_results=3)
    except Exception:
        log.debug("auto_recall failed", exc_info=True)
        return ""
    if not results:
        return ""
    lines = [f"- {r['text']}" for r in results]
    return "Relevant memories:\n" + "\n".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Spidy v2 — local voice assistant")
    parser.add_argument(
        "--resume",
        metavar="SESSION_ID",
        help="Resume a previous session from its latest checkpoint.",
    )
    return parser.parse_args()


def main() -> None:
    configure_logging()
    args = parse_args()
    cfg.ensure_data_dir()

    session_id = args.resume or uuid.uuid4().hex[:12]
    log.info("Starting Spidy v2  session=%s  (Ctrl+C to exit)", session_id)

    # ── Initialise subsystems ──────────────────────────────────────────────
    llm = LLMEngine()
    _check_ollama(llm)

    guardian = Guardian(session_id=session_id)
    stm = ShortTermMemory()
    ltm = LongTermMemory()
    cpm = CheckpointManager()
    set_long_term_memory(ltm)

    # ── Resume from checkpoint if requested ────────────────────────────────
    if args.resume:
        cp = cpm.load_latest(args.resume)
        if cp:
            stm.load_from(cp["messages"], cp["turn_count"])
            log.info(
                "Resumed session=%s from checkpoint=%d label=%r turns=%d",
                args.resume, cp["id"], cp["label"], cp["turn_count"],
            )
        else:
            log.warning("No checkpoint found for session=%s, starting fresh", args.resume)

    stt = SpeechToText()
    tools = openai_tool_definitions()

    def guarded_tool_runner(name: str, arguments_json: str) -> str:
        return guardian.guarded_run(name, arguments_json, run_tool_call)

    try:
        stt.start()
    except Exception:
        log.exception("Failed to start microphone / hotkey listener")
        sys.exit(1)

    log.info(
        "Subsystems ready: stt=%s  llm=%s  memory_turns=%d  tools=%d  dry_run=%s",
        cfg.MLX_WHISPER_MODEL,
        llm.model,
        cfg.SHORT_TERM_MAX_TURNS,
        len(tools),
        cfg.DRY_RUN,
    )

    turn = stm.turn_count
    try:
        while True:
            turn += 1
            guardian.reset_turn()
            t_turn = time.perf_counter()
            log.info("=== Turn %d: waiting for speech ===", turn)

            # ── Step 1: Speech-to-Text ─────────────────────────────────────
            t_listen = time.perf_counter()
            user_text = stt.listen_once(timeout=300.0)
            listen_ms = (time.perf_counter() - t_listen) * 1000
            log.info(
                "turn=%d step=stt latency_ms=%.1f text=%r",
                turn, listen_ms,
                user_text[:200] + ("..." if len(user_text) > 200 else ""),
            )

            if not user_text.strip():
                log.info("Empty transcript, skipping.")
                continue

            # ── Step 2: Auto-recall from long-term memory ──────────────────
            memory_context = _auto_recall(ltm, user_text)

            # ── Step 3: Add to short-term memory & build prompt ────────────
            stm.add_user(user_text)
            messages = stm.build_prompt()

            if memory_context:
                messages.insert(1, {"role": "system", "content": memory_context})

            # ── Step 4: LLM with tools (through Guardian) ──────────────────
            t_llm = time.perf_counter()

            try:
                answer = llm.chat_with_tools(
                    messages,
                    tools,
                    guarded_tool_runner,
                    on_tool_messages=lambda msgs: _persist_intermediate(stm, msgs),
                )
            except Exception:
                log.exception("LLM or tool pipeline failed")
                speak("Sorry, I could not reach the language model or tools.")
                continue

            llm_ms = (time.perf_counter() - t_llm) * 1000
            log.info("turn=%d step=llm_with_tools latency_ms=%.1f", turn, llm_ms)

            # ── Step 5: Save assistant reply to memory ─────────────────────
            if answer:
                stm.add_assistant(answer)

                # ── Step 6: Text-to-Speech ─────────────────────────────────
                t_say = time.perf_counter()
                speak(answer)
                say_ms = (time.perf_counter() - t_say) * 1000
                log.info("turn=%d step=tts latency_ms=%.1f", turn, say_ms)
            else:
                log.warning("turn=%d: empty model reply", turn)

            # ── Auto-checkpoint ────────────────────────────────────────────
            if turn % cfg.AUTO_CHECKPOINT_EVERY == 0:
                cpm.save(
                    session_id=session_id,
                    messages=stm.to_serializable(),
                    turn_count=stm.turn_count,
                    label=f"auto-turn-{turn}",
                )

            total_ms = (time.perf_counter() - t_turn) * 1000
            log.info(
                "=== Turn %d complete  end_to_end_ms=%.1f  memory_turns=%d ===",
                turn, total_ms, stm.turn_count,
            )

    except KeyboardInterrupt:
        log.info("Interrupted; saving final checkpoint...")
        cpm.save(
            session_id=session_id,
            messages=stm.to_serializable(),
            turn_count=stm.turn_count,
            label="shutdown",
        )
    finally:
        stt.stop()
        guardian.close()
        ltm.close()
        cpm.close()
        log.info("Spidy shutdown complete.")


if __name__ == "__main__":
    main()
