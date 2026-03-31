"""
Text-to-speech using the native macOS `say` command.

Supports sentence-level streaming: splits text into sentences and speaks
each one immediately, so the first words are audible within ~200ms instead
of waiting for the full block to synthesize.

Call ``interrupt()`` to immediately kill any active speech (e.g. when the
user starts recording via the hotkey).
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import threading
import time

log = logging.getLogger(__name__)

_SAY = shutil.which("say")

_ABBREVS = {"mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc", "inc", "ltd", "co", "no"}

_SENTENCE_RE = re.compile(
    r'(?<=[.!?…])'
    r'(?:\s*["\'\)\]]*)'
    r'\s+'
)

_active_proc: subprocess.Popen | None = None
_proc_lock = threading.Lock()
_interrupted = threading.Event()


def interrupt() -> None:
    """Kill any running `say` process immediately."""
    global _active_proc
    _interrupted.set()
    with _proc_lock:
        if _active_proc and _active_proc.poll() is None:
            log.info("TTS interrupted — killing active say process pid=%d", _active_proc.pid)
            _active_proc.kill()
            _active_proc.wait()
            _active_proc = None


def _split_sentences(text: str) -> list[str]:
    """Split text on sentence boundaries, respecting common abbreviations."""
    raw_parts = _SENTENCE_RE.split(text.strip())
    merged: list[str] = []
    for p in raw_parts:
        p = p.strip()
        if not p:
            continue
        if merged and _ends_with_abbreviation(merged[-1]):
            merged[-1] = merged[-1] + " " + p
        else:
            merged.append(p)
    return merged


def _ends_with_abbreviation(s: str) -> bool:
    if not s.endswith("."):
        return False
    last_word = s.rstrip(".").rsplit(None, 1)[-1].lower() if s.rstrip(".") else ""
    return last_word in _ABBREVS


def _say_one(text: str, voice: str | None = None) -> float:
    """Speak a single chunk. Returns elapsed ms. Raises if interrupted."""
    global _active_proc
    if _interrupted.is_set():
        return 0.0

    cmd = [_SAY]
    if voice:
        cmd.extend(["-v", voice])
    cmd.append(text)

    t0 = time.perf_counter()
    with _proc_lock:
        _active_proc = subprocess.Popen(cmd)
    _active_proc.wait()
    with _proc_lock:
        _active_proc = None

    if _interrupted.is_set():
        return 0.0
    return (time.perf_counter() - t0) * 1000


def speak(text: str, *, voice: str | None = None) -> None:
    """
    Speak text using macOS `say` with sentence-level streaming.

    Splits into sentences and calls `say` on each one sequentially.
    The first sentence starts playing immediately (~200ms) instead of
    waiting for the full text to synthesize.

    Speech can be interrupted mid-sentence by calling ``interrupt()``.
    """
    if not text or not text.strip():
        log.warning("speak: empty text, skipping")
        return

    if not _SAY:
        raise RuntimeError("macOS `say` command not found on PATH.")

    _interrupted.clear()

    sentences = _split_sentences(text)
    if not sentences:
        return

    t0 = time.perf_counter()

    if len(sentences) == 1:
        elapsed = _say_one(sentences[0], voice)
        if _interrupted.is_set():
            log.info("tts interrupted during playback")
            return
        log.info("tts single-sentence latency_ms=%.1f chars=%d", elapsed, len(text))
        return

    log.info("tts streaming %d sentences, total_chars=%d", len(sentences), len(text))
    for i, sentence in enumerate(sentences):
        if _interrupted.is_set():
            log.info("tts interrupted after sentence %d/%d", i, len(sentences))
            return
        s_ms = _say_one(sentence, voice)
        log.debug("tts sentence %d/%d latency_ms=%.1f chars=%d", i + 1, len(sentences), s_ms, len(sentence))

    if _interrupted.is_set():
        log.info("tts interrupted during playback")
        return

    total_ms = (time.perf_counter() - t0) * 1000
    log.info("tts all sentences done total_ms=%.1f", total_ms)
