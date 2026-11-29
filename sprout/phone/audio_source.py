"""Audio sources for SPROUT: iPhone PhoneAudioSource and LaptopMicSource."""

from __future__ import annotations

import abc
import asyncio
import logging
import threading
import time
from typing import Callable, Optional

import numpy as np

logger = logging.getLogger("sprout.audio_source")


class BaseAudioSource(abc.ABC):
    """Abstract interface for audio capture sources supplying 16 kHz mono Int16 PCM frames."""

    def __init__(self, sample_rate: int = 16000) -> None:
        self.sample_rate = sample_rate
        self.callback: Optional[Callable[[np.ndarray], None]] = None
        self.is_active = False

    def set_callback(self, callback: Callable[[np.ndarray], None]) -> None:
        self.callback = callback

    @abc.abstractmethod
    def start(self) -> None:
        pass

    @abc.abstractmethod
    def stop(self) -> None:
        pass


class PhoneAudioSource(BaseAudioSource):
    """Ingests 16 kHz mono Int16 PCM chunks streamed from the iPhone over binary WebSocket (0x02 prefix)."""

    def __init__(self, sample_rate: int = 16000) -> None:
        super().__init__(sample_rate)
        self.last_chunk_time: float = 0.0
        self.chunk_count: int = 0
        self.sample_count: int = 0
        self.last_peak: int = 0

    def start(self) -> None:
        self.is_active = True
        logger.info("PhoneAudioSource activated. Waiting for binary audio frames from iPhone.")

    def stop(self) -> None:
        self.is_active = False
        logger.info("PhoneAudioSource deactivated.")

    def feed_pcm_bytes(self, pcm_bytes: bytes) -> None:
        """Called when a binary audio packet arrives from /ws/phone."""
        if not self.is_active:
            return
        try:
            samples = np.frombuffer(pcm_bytes, dtype=np.int16)
            if samples.size == 0:
                return
            self.last_chunk_time = time.monotonic()
            self.chunk_count += 1
            self.sample_count += int(samples.size)
            self.last_peak = int(np.max(np.abs(samples.astype(np.int32))))
            if self.callback:
                self.callback(samples.copy())
        except Exception as exc:
            logger.error("Error parsing PCM audio chunk from phone: %s", exc)

    def get_metrics(self) -> dict[str, int | float | bool]:
        age = time.monotonic() - self.last_chunk_time if self.last_chunk_time else 999.0
        return {
            "active": self.is_active,
            "chunks": self.chunk_count,
            "samples": self.sample_count,
            "peak": self.last_peak,
            "age_seconds": round(age, 2),
            "streaming": self.is_active and age < 1.0,
        }


class LaptopMicSource(BaseAudioSource):
    """Captures microphone audio locally via sounddevice as fallback."""

    def __init__(self, sample_rate: int = 16000, device_index: Optional[int] = None) -> None:
        super().__init__(sample_rate)
        self.device_index = device_index
        self._stream = None
        self._lock = threading.Lock()

    def start(self) -> None:
        with self._lock:
            if self.is_active:
                return
            try:
                import sounddevice as sd

                def _audio_callback(indata, frames, time_info, status):
                    if status and logger.isEnabledFor(logging.DEBUG):
                        logger.debug("Sounddevice input status: %s", status)
                    if self.callback and self.is_active:
                        # Extract mono channel and scale to int16
                        mono = indata[:, 0]
                        if indata.dtype == np.float32:
                            int16_samples = (np.clip(mono, -1.0, 1.0) * 32767).astype(np.int16)
                        else:
                            int16_samples = mono.astype(np.int16)
                        self.callback(int16_samples)

                self._stream = sd.InputStream(
                    samplerate=self.sample_rate,
                    channels=1,
                    dtype="int16",
                    device=self.device_index,
                    callback=_audio_callback,
                    blocksize=1280,  # 80ms at 16kHz
                )
                self._stream.start()
                self.is_active = True
                logger.info("LaptopMicSource started on device %s at %d Hz.", self.device_index, self.sample_rate)
            except Exception as exc:
                logger.error("Failed to start LaptopMicSource: %s", exc)
                self.is_active = False

    def stop(self) -> None:
        with self._lock:
            if self._stream:
                try:
                    self._stream.stop()
                    self._stream.close()
                except Exception:
                    pass
                self._stream = None
            self.is_active = False
            logger.info("LaptopMicSource stopped.")
