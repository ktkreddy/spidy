"""
Speech-to-text with dual activation: wake word ("Hey Spidy") and push-to-talk.

Both activation methods share a single microphone stream and feed captured
audio into the same queue for MLX Whisper transcription.

Wake word detection runs continuously via OpenWakeWord.  Push-to-talk uses
a configurable keyboard combo (default: Left Shift + S).

Requires microphone and Accessibility permissions for global hotkeys on macOS.
"""

from __future__ import annotations

import logging
import os
import queue
import threading
import time

import mlx_whisper
import numpy as np
import sounddevice as sd
from pynput.keyboard import Key, KeyCode, Listener

import config as cfg
from wake_word import WakeWordDetector, CHUNK_SAMPLES

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
MIN_SAMPLES = int(0.35 * SAMPLE_RATE)
DEFAULT_WHISPER_REPO = os.environ.get(
    "MLX_WHISPER_MODEL",
    "mlx-community/whisper-large-v3-turbo",
)

_SPECIAL_KEYS: dict[str, Key] = {
    "shift_l": Key.shift_l, "shift_r": Key.shift_r, "shift": Key.shift,
    "ctrl_l": Key.ctrl_l, "ctrl_r": Key.ctrl_r, "ctrl": Key.ctrl,
    "alt_l": Key.alt_l, "alt_r": Key.alt_r, "alt": Key.alt,
    "cmd": Key.cmd, "cmd_l": Key.cmd_l, "cmd_r": Key.cmd_r,
    "f1": Key.f1, "f2": Key.f2, "f3": Key.f3, "f4": Key.f4,
    "f5": Key.f5, "f6": Key.f6, "f7": Key.f7, "f8": Key.f8,
    "f9": Key.f9, "f10": Key.f10, "f11": Key.f11, "f12": Key.f12,
    "f13": Key.f13, "space": Key.space, "tab": Key.tab,
}


def _parse_key(name: str) -> Key | KeyCode:
    name = name.lower().strip()
    if name in _SPECIAL_KEYS:
        return _SPECIAL_KEYS[name]
    if len(name) == 1:
        return KeyCode.from_char(name)
    raise ValueError(f"Unknown key name: {name!r}")


def _parse_hotkey(spec: str) -> tuple[Key | KeyCode, ...]:
    parts = [p.strip() for p in spec.split("+") if p.strip()]
    return tuple(_parse_key(p) for p in parts)


class SpeechToText:
    """
    Dual-activation speech capture + MLX Whisper transcription.

    A single ``sd.InputStream`` feeds audio to both the wake word detector
    (always running) and the push-to-talk recorder (activated by hotkey combo).
    Both paths put finalised audio into ``_audio_queue`` for Whisper.
    """

    def __init__(
        self,
        *,
        whisper_repo: str | None = None,
        hotkey_spec: str | None = None,
        on_wake: callable | None = None,
        on_recording_done: callable | None = None,
    ) -> None:
        self._whisper_repo = whisper_repo or DEFAULT_WHISPER_REPO
        spec = hotkey_spec or os.environ.get("VOICE_HOTKEY", "shift_l+s")
        self._combo = _parse_hotkey(spec)
        self._combo_label = "+".join(str(k) for k in self._combo)
        self._held: set[Key | KeyCode] = set()

        self._ptt_recording = False
        self._ptt_chunks: list[np.ndarray] = []
        self._ptt_lock = threading.Lock()

        self._audio_queue: queue.Queue[np.ndarray | None] = queue.Queue()

        self._ww_buffer: list[np.ndarray] = []
        self._ww_buffer_samples = 0
        self._ww_detector = WakeWordDetector(
            audio_queue=self._audio_queue,
            on_wake=on_wake,
            on_recording_done=on_recording_done,
        )

        self._listener: Listener | None = None
        self._stream: sd.InputStream | None = None
        self._stopped = threading.Event()

    @property
    def wake_word_enabled(self) -> bool:
        return self._ww_detector.enabled

    @property
    def wake_word_state(self) -> str:
        return self._ww_detector.state

    def _audio_callback(self, indata: np.ndarray, frames: int, t, status) -> None:
        """Shared mic callback — feeds both wake word and PTT."""
        if status:
            log.debug("sounddevice status: %s", status)

        audio = indata[:, 0].copy() if indata.ndim > 1 else indata.copy().reshape(-1)

        with self._ptt_lock:
            if self._ptt_recording:
                self._ptt_chunks.append(audio.copy())

        if self._ww_detector.enabled and not self._ptt_recording:
            self._ww_buffer.append(audio)
            self._ww_buffer_samples += audio.shape[0]

            while self._ww_buffer_samples >= CHUNK_SAMPLES:
                concat = np.concatenate(self._ww_buffer)
                chunk = concat[:CHUNK_SAMPLES]
                leftover = concat[CHUNK_SAMPLES:]
                self._ww_buffer = [leftover] if leftover.size > 0 else []
                self._ww_buffer_samples = leftover.size
                self._ww_detector.feed(chunk)

    # ── Push-to-talk ──────────────────────────────────────────────────────────

    def _normalise(self, key) -> Key | KeyCode:
        if isinstance(key, KeyCode) and key.char:
            return KeyCode.from_char(key.char.lower())
        return key

    def _on_press(self, key) -> None:
        norm = self._normalise(key)
        with self._ptt_lock:
            if norm in self._combo:
                self._held.add(norm)
            if not self._ptt_recording and all(k in self._held for k in self._combo):
                self._ptt_chunks.clear()
                self._ptt_recording = True
                log.info("PTT recording started (%s)", self._combo_label)
                try:
                    from text_to_speech import interrupt as tts_interrupt
                    tts_interrupt()
                except Exception:
                    pass

    def _on_release(self, key) -> None:
        norm = self._normalise(key)
        with self._ptt_lock:
            self._held.discard(norm)
            if not self._ptt_recording:
                return
            if norm not in self._combo:
                return
            self._ptt_recording = False
            chunks = [c.copy() for c in self._ptt_chunks]
            self._ptt_chunks.clear()

        if not chunks:
            log.warning("PTT release: no audio captured")
            self._audio_queue.put(np.zeros((0,), dtype=np.float32))
            return
        audio = np.concatenate(chunks, axis=0).reshape(-1).astype(np.float32)
        log.info(
            "PTT release: samples=%d duration_ms=%.1f",
            audio.shape[0],
            audio.shape[0] / SAMPLE_RATE * 1000.0,
        )
        self._audio_queue.put(audio)

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self) -> None:
        if self._stream is not None:
            return

        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            callback=self._audio_callback,
        )
        self._stream.start()
        self._listener = Listener(on_press=self._on_press, on_release=self._on_release)
        self._listener.start()

        modes = []
        if self._ww_detector.enabled:
            modes.append(f"wake_word({cfg.WAKE_WORD_MODEL})")
        modes.append(f"PTT({self._combo_label})")
        log.info(
            "SpeechToText started sample_rate=%d whisper=%s modes=%s",
            SAMPLE_RATE,
            self._whisper_repo,
            " + ".join(modes),
        )

    def stop(self) -> None:
        self._stopped.set()
        if self._listener:
            self._listener.stop()
            self._listener = None
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        log.info("SpeechToText stopped")

    def listen_once(self, timeout: float | None = 120.0) -> str:
        """Block until audio is captured (via wake word or PTT), then transcribe."""
        if self._stream is None:
            self.start()
        log.debug("Waiting for voice input (wake word or PTT)...")
        t_wait = time.perf_counter()
        try:
            audio = self._audio_queue.get(timeout=timeout)
        except queue.Empty:
            log.debug("listen_once idle timeout (%.0fs)", timeout or 0)
            return ""
        wait_ms = (time.perf_counter() - t_wait) * 1000
        log.info("listen_once queue wait latency_ms=%.1f", wait_ms)

        if audio is None or audio.size == 0:
            return ""
        if audio.size < MIN_SAMPLES:
            log.warning("Audio too short samples=%d (min=%d)", audio.size, MIN_SAMPLES)
            return ""

        t_tr = time.perf_counter()
        result = mlx_whisper.transcribe(
            audio,
            path_or_hf_repo=self._whisper_repo,
            verbose=None,
        )
        tr_ms = (time.perf_counter() - t_tr) * 1000
        text = (result.get("text") or "").strip()
        log.info(
            "mlx_whisper.transcribe latency_ms=%.1f text_len=%d",
            tr_ms,
            len(text),
        )
        return text


def record_on_hotkey_and_transcribe(
    whisper_repo: str | None = None,
    hotkey_spec: str | None = None,
) -> str:
    """One-shot helper: create engine, wait for one utterance, return text, stop."""
    engine = SpeechToText(whisper_repo=whisper_repo, hotkey_spec=hotkey_spec)
    try:
        engine.start()
        return engine.listen_once()
    finally:
        engine.stop()
