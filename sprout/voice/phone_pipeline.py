"""Local wake-word and speech pipeline for PCM received from the phone."""

from __future__ import annotations

import asyncio
import logging
import queue
import threading
import time
import uuid
import wave
from pathlib import Path
from typing import Any

import numpy as np

from sprout.core.paths import MODELS_DIR, RECORDINGS_DIR
from sprout.voice.dialog_manager import SproutDialogManager
from sprout.voice.engines.stt.whistle import WhistleSTT
from sprout.voice.engines.wakeword.openwakeword import OpenWakeWordEngine

logger = logging.getLogger("sprout.phone_voice")


class PhoneVoicePipeline:
    """Consume 16 kHz PCM off the WebSocket loop and answer KIWI wake-word turns locally."""

    def __init__(self, source: Any, face_bridge: Any, speech_manager: Any, loop: asyncio.AbstractEventLoop):
        self.source = source
        self.face = face_bridge
        self.speech = speech_manager
        self.loop = loop
        self.dialog = SproutDialogManager()
        self._queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=24)
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._wake_engine: OpenWakeWordEngine | None = None
        self._stt: WhistleSTT | None = None
        self._last_error = ""
        self._wake_hits = 0
        self._capture: list[np.ndarray] = []
        self._last_voice_at = 0.0
        self._capture_started = 0.0
        self._capture_speech_detected = False
        self._pre_roll: list[np.ndarray] = []
        self._listening = False
        self._last_score = 0.0
        self._last_transcript = ""
        self.frames_dropped = 0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
        self._stop.clear()
        self.source.set_callback(self.submit)
        self.source.start()
        self._thread = threading.Thread(target=self._run, name="sprout-phone-voice", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.source.stop()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def submit(self, samples: np.ndarray) -> None:
        try:
            self._queue.put_nowait(np.asarray(samples, dtype=np.int16).copy())
        except queue.Full:
            self.frames_dropped += 1

    def get_status(self) -> dict[str, Any]:
        return {
            "running": bool(self._thread and self._thread.is_alive()),
            "listening": self._listening,
            "last_wake_score": round(self._last_score, 3),
            "last_transcript": self._last_transcript,
            "frames_dropped": self.frames_dropped,
            "queue_depth": self._queue.qsize(),
            "error": self._last_error,
        }

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                samples = self._queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                self._process(samples)
            except Exception as exc:
                self._last_error = str(exc)[:240]
                logger.exception("Phone voice pipeline failed: %s", exc)

    def _process(self, samples: np.ndarray) -> None:
        now = time.monotonic()
        energy = float(np.sqrt(np.mean(samples.astype(np.float32) ** 2))) if samples.size else 0.0
        if energy >= 420:
            self._last_voice_at = now
        self._pre_roll.append(samples)
        self._pre_roll = self._pre_roll[-5:]

        if self._capture:
            self._capture.append(samples)
            self._capture_speech_detected = self._capture_speech_detected or energy >= 420
            duration = now - self._capture_started
            quiet_for = now - self._last_voice_at
            if duration >= 8.0 or (duration >= 0.9 and quiet_for >= 0.85):
                audio = np.concatenate(self._capture)
                self._capture = []
                self._set_listening(False)
                if duration >= 0.9 and self._capture_speech_detected:
                    self._transcribe_and_reply(audio)
                self._capture_speech_detected = False
            return

        try:
            if self._wake_engine is None:
                self._wake_engine = OpenWakeWordEngine(
                    model_path=str(MODELS_DIR / "kiwi.onnx"), threshold=0.70, vad_threshold=0.45
                )
            result = self._wake_engine.process_frame(samples)
            self._last_score = float(result.get("score", 0.0))
        except Exception as exc:
            self._last_error = f"Wake-word engine unavailable: {exc}"[:240]
            return

        if self._last_score >= 0.70 and energy >= 250:
            self._wake_hits += 1
        else:
            self._wake_hits = max(0, self._wake_hits - 1)
        if self._wake_hits >= 2:
            self._wake_hits = 0
            self._capture = list(self._pre_roll)
            self._capture_started = now
            self._last_voice_at = now
            self._capture_speech_detected = energy >= 420
            self._set_listening(True)
            logger.info("KIWI wake word detected from phone microphone.")

    def _set_listening(self, active: bool) -> None:
        self._listening = active
        try:
            asyncio.run_coroutine_threadsafe(self.face.set_listening(active), self.loop)
        except RuntimeError:
            pass

    def _transcribe_and_reply(self, samples: np.ndarray) -> None:
        path = RECORDINGS_DIR / f"phone_{uuid.uuid4().hex[:12]}.wav"
        with wave.open(str(path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(samples.astype("<i2", copy=False).tobytes())
        try:
            if self._stt is None:
                self._stt = WhistleSTT(language="en")
            transcript = self._stt.transcribe(path).get("text", "").strip()
            self._last_transcript = transcript
            if not transcript:
                return
            reply = self.dialog.generate_response(transcript)
            asyncio.run_coroutine_threadsafe(
                self.speech.enqueue(reply, category="conversation", emotion="playful", source="phone_voice"),
                self.loop,
            )
        except Exception as exc:
            self._last_error = f"Local speech recognition unavailable: {exc}"[:240]
            logger.error(self._last_error)
        finally:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
