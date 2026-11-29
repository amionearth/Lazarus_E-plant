"""SpeechManager: Prioritized speech queue, TTS generation, and phone synchronization."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Coroutine, Optional

from sprout.core.paths import OUTPUTS_DIR

logger = logging.getLogger("sprout.speech_manager")

PRIORITIES = {
    "conversation": 100,
    "begging": 80,
    "recovered": 70,
    "judging": 50,
    "greeting": 45,
    "lonely": 30,
    "idle": 10,
}


@dataclass(order=True)
class SpeechJob:
    priority: int
    created_at: float = field(compare=False)
    job_id: str = field(compare=False)
    text: str = field(compare=False)
    emotion: str = field(compare=False, default="smug")
    intensity: float = field(compare=False, default=0.7)
    voice_speed: float = field(compare=False, default=0.8)
    voice_pitch: float = field(compare=False, default=4.0)
    audio_path: Optional[str] = field(compare=False, default=None)
    duration_s: float = field(compare=False, default=2.5)
    source: str = field(compare=False, default="behavior")


class SpeechManager:
    """Single-speaker prioritized queue managing TTS synthesis and phone playback delivery."""

    def __init__(
        self,
        tts_synthesizer: Optional[Callable[[str, float, float], Coroutine[Any, Any, tuple[str, float]]]] = None,
        phone_deliver_fn: Optional[Callable[[SpeechJob], Coroutine[Any, Any, None]]] = None,
        max_job_age_s: float = 10.0,
    ) -> None:
        self.tts_synthesizer = tts_synthesizer
        self.phone_deliver_fn = phone_deliver_fn
        self.max_job_age_s = max_job_age_s
        self._queue: asyncio.PriorityQueue[SpeechJob] = asyncio.PriorityQueue()
        self._is_speaking = False
        self._lock = asyncio.Lock()
        self._worker_task: Optional[asyncio.Task] = None
        self._running = False
        self._current_speech_id: Optional[str] = None
        self._speech_done_event = asyncio.Event()

    def start(self) -> None:
        if not self._running:
            self._running = True
            self._worker_task = asyncio.create_task(self._process_queue())
            logger.info("SpeechManager background worker started.")

    def stop(self) -> None:
        self._running = False
        if self._worker_task:
            self._worker_task.cancel()
            self._worker_task = None
        logger.info("SpeechManager stopped.")

    async def enqueue(
        self,
        text: str,
        category: str = "idle",
        emotion: str = "smug",
        intensity: float = 0.7,
        voice_speed: float = 0.8,
        voice_pitch: float = 4.0,
        source: str = "behavior",
    ) -> str:
        """Enqueue speech item with priority based on category."""
        # Clean text
        clean_text = text.strip()
        if not clean_text:
            return ""

        # Priority is inverted for PriorityQueue (lowest number pops first)
        priority_val = 1000 - PRIORITIES.get(category, 10)
        job_id = f"spk_{int(time.time()*1000)}_{uuid.uuid4().hex[:6]}"
        job = SpeechJob(
            priority=priority_val,
            created_at=time.time(),
            job_id=job_id,
            text=clean_text,
            emotion=emotion,
            intensity=intensity,
            voice_speed=voice_speed,
            voice_pitch=voice_pitch,
            source=source,
        )
        await self._queue.put(job)
        logger.info("Enqueued speech [%s] priority=%d: %r", category, PRIORITIES.get(category, 10), clean_text)
        return job_id

    async def _process_queue(self) -> None:
        while self._running:
            try:
                job = await self._queue.get()
                now = time.time()
                # Drop stale jobs older than max_job_age_s (except direct user conversation)
                if (now - job.created_at) > self.max_job_age_s and (1000 - job.priority) < 100:
                    logger.warning("Dropped stale speech job %s (age=%.1fs)", job.job_id, now - job.created_at)
                    self._queue.task_done()
                    continue

                async with self._lock:
                    self._is_speaking = True
                    self._current_speech_id = job.job_id
                    self._speech_done_event.clear()

                    # 1. Synthesize TTS if synthesizer available
                    if self.tts_synthesizer:
                        try:
                            audio_url, duration = await self.tts_synthesizer(job.text, job.voice_speed, job.voice_pitch)
                            job.audio_path = audio_url
                            job.duration_s = duration
                        except Exception as exc:
                            logger.error("TTS Synthesis error for %s: %s", job.job_id, exc)

                    # 2. Deliver to phone
                    if self.phone_deliver_fn:
                        try:
                            await self.phone_deliver_fn(job)
                        except Exception as exc:
                            logger.error("Error delivering speech to phone: %s", exc)

                    # 3. Wait for audio_ended from phone or duration + fallback timeout
                    timeout_duration = max(2.0, job.duration_s + 1.6)
                    try:
                        await asyncio.wait_for(self._speech_done_event.wait(), timeout=timeout_duration)
                    except asyncio.TimeoutError:
                        logger.info("Speech playback completed via fallback timeout (%.1fs)", timeout_duration)

                    # 4. Echo cooldown (1600ms)
                    await asyncio.sleep(1.6)
                    self._is_speaking = False
                    self._current_speech_id = None
                    self._queue.task_done()

            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Error in speech manager processing loop: %s", exc)
                self._is_speaking = False
                await asyncio.sleep(0.5)

    def on_audio_ended(self, speech_id: str) -> None:
        """Called when phone reports audio_ended message."""
        if self._current_speech_id and (speech_id == self._current_speech_id or not speech_id):
            logger.info("Speech %s confirmed finished by phone.", speech_id)
            self._speech_done_event.set()

    @property
    def is_speaking(self) -> bool:
        return self._is_speaking
