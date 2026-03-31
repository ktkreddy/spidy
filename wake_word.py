"""
Always-on wake word detection using OpenWakeWord.

Listens for "Hey Spidy" (via hey_jarvis fallback model or a custom ONNX model)
on the shared microphone stream. When triggered, records the user's command
until silence is detected, then puts the audio into a queue for Whisper
transcription.
"""

from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

import config as cfg

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
CHUNK_SAMPLES = 1280  # 80ms at 16kHz — what OpenWakeWord expects
RMS_SILENCE_THRESHOLD = float(os.environ.get("RMS_SILENCE_THRESHOLD", "0.008"))
SPEECH_START_THRESHOLD = float(os.environ.get("SPEECH_START_THRESHOLD", "0.012"))


def _rms(audio: np.ndarray) -> float:
    """Root mean square energy of an audio chunk."""
    if audio.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))


class WakeWordDetector:
    """
    Processes 80ms audio chunks for wake word detection, then records the
    user's command until silence. Thread-safe — designed to be called from
    the sounddevice audio callback thread.
    """

    def __init__(
        self,
        audio_queue,
        on_wake: callable | None = None,
        on_recording_done: callable | None = None,
    ) -> None:
        self._audio_queue = audio_queue
        self._on_wake = on_wake
        self._on_recording_done = on_recording_done
        self._lock = threading.Lock()

        self._oww_model = None
        self._model_label: str = ""
        self._threshold = cfg.WAKE_WORD_THRESHOLD
        self._silence_timeout = cfg.SILENCE_TIMEOUT_S
        self._max_record = cfg.MAX_RECORD_S

        self._state: str = "listening"  # listening | recording
        self._command_chunks: list[np.ndarray] = []
        self._silence_start: float | None = None
        self._record_start: float | None = None
        self._speech_detected = False

        self._enabled = cfg.WAKE_WORD_ENABLED
        if self._enabled:
            self._load_model()

    def _load_model(self) -> None:
        try:
            from openwakeword.model import Model as OWWModel

            model_spec = cfg.WAKE_WORD_MODEL
            custom_path = Path(cfg.PROJECT_ROOT) / "models" / f"{model_spec}.onnx"

            if custom_path.is_file():
                log.info("Loading custom wake word model: %s", custom_path)
                self._oww_model = OWWModel(
                    wakeword_models=[str(custom_path)],
                    inference_framework="onnx",
                )
                self._model_label = custom_path.stem
            else:
                log.info("Loading pre-trained wake word model: %s", model_spec)
                self._oww_model = OWWModel(
                    wakeword_models=[model_spec],
                    inference_framework="onnx",
                )
                self._model_label = model_spec

            log.info(
                "Wake word detector ready model=%s threshold=%.2f",
                self._model_label,
                self._threshold,
            )
        except Exception:
            log.exception("Failed to load wake word model — wake word detection disabled")
            self._enabled = False

    @property
    def enabled(self) -> bool:
        return self._enabled and self._oww_model is not None

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    def feed(self, chunk: np.ndarray) -> None:
        """
        Feed an 80ms audio chunk (1280 float32 samples at 16kHz).
        Called from the audio callback thread.
        """
        if not self.enabled:
            return

        with self._lock:
            if self._state == "listening":
                self._check_wake_word(chunk)
            elif self._state == "recording":
                self._record_chunk(chunk)

    def _check_wake_word(self, chunk: np.ndarray) -> None:
        """Run wake word detection on the chunk."""
        audio_int16 = (chunk * 32767).astype(np.int16)
        prediction = self._oww_model.predict(audio_int16)

        score = prediction.get(self._model_label, 0.0)
        if score >= self._threshold:
            log.info(
                "Wake word detected! model=%s score=%.3f",
                self._model_label,
                score,
            )
            self._state = "recording"
            self._command_chunks = []
            self._silence_start = None
            self._record_start = time.monotonic()
            self._speech_detected = False

            try:
                from text_to_speech import interrupt as tts_interrupt
                tts_interrupt()
            except Exception:
                pass

            if self._on_wake:
                try:
                    self._on_wake()
                except Exception:
                    log.debug("on_wake callback error", exc_info=True)

            threading.Thread(target=self._play_ack, daemon=True).start()

    def _record_chunk(self, chunk: np.ndarray) -> None:
        """Accumulate audio and check for end-of-speech via silence detection."""
        self._command_chunks.append(chunk.copy())
        rms = _rms(chunk)
        now = time.monotonic()

        if not self._speech_detected:
            if rms >= SPEECH_START_THRESHOLD:
                self._speech_detected = True
                self._silence_start = None
            elif now - self._record_start > 3.0:
                log.info("Wake word triggered but no speech detected — cancelling")
                self._state = "listening"
                self._command_chunks.clear()
                self._oww_model.reset()
                return
            return

        if rms < RMS_SILENCE_THRESHOLD:
            if self._silence_start is None:
                self._silence_start = now
            elif now - self._silence_start >= self._silence_timeout:
                self._finish_recording("silence")
                return
        else:
            self._silence_start = None

        if now - self._record_start >= self._max_record:
            self._finish_recording("max_duration")

    def _finish_recording(self, reason: str) -> None:
        """Finalise the recording and push audio to the transcription queue."""
        chunks = self._command_chunks
        self._command_chunks = []
        self._state = "listening"

        if self._oww_model:
            self._oww_model.reset()

        if not chunks:
            log.warning("Wake word recording empty")
            return

        audio = np.concatenate(chunks, axis=0).reshape(-1).astype(np.float32)
        duration_ms = audio.shape[0] / SAMPLE_RATE * 1000
        log.info(
            "Wake word recording done reason=%s duration_ms=%.0f samples=%d",
            reason,
            duration_ms,
            audio.shape[0],
        )

        min_samples = int(0.35 * SAMPLE_RATE)
        if audio.shape[0] < min_samples:
            log.warning("Wake word recording too short — discarding")
            return

        self._audio_queue.put(audio)

        if self._on_recording_done:
            try:
                self._on_recording_done()
            except Exception:
                log.debug("on_recording_done callback error", exc_info=True)

    @staticmethod
    def _play_ack() -> None:
        """Play a short acknowledgement sound."""
        try:
            subprocess.run(
                ["afplay", "/System/Library/Sounds/Tink.aiff"],
                timeout=2,
                capture_output=True,
            )
        except Exception:
            log.debug("Ack sound failed", exc_info=True)
