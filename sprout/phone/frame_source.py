"""Phone camera frame source and latest-frame-only buffer."""

from __future__ import annotations

import asyncio
import io
import logging
import threading
import time
from typing import Optional

import cv2
import numpy as np
from PIL import Image

logger = logging.getLogger("sprout.frame_source")


class PhoneFrameSource:
    """Receives binary JPEG camera frames from iPhone (0x01 prefix) and maintains a thread-safe latest-frame-only buffer."""

    def __init__(self, target_fps: float = 5.0) -> None:
        self.target_fps = target_fps
        self._latest_jpeg: Optional[bytes] = None
        self._latest_rgb: Optional[np.ndarray] = None
        self._lock = threading.Lock()
        
        # Telemetry & metrics
        self.frame_count: int = 0
        self.dropped_count: int = 0
        self.width: int = 720
        self.height: int = 1280
        self.last_frame_time: float = 0.0
        self.measured_fps: float = 0.0
        self._fps_history: list[float] = []

    def feed_jpeg_bytes(self, jpeg_bytes: bytes) -> None:
        """Called upon arrival of binary 0x01 payload from /ws/phone."""
        now = time.perf_counter()
        with self._lock:
            if self._latest_jpeg is not None:
                self.dropped_count += 1
            self._latest_jpeg = jpeg_bytes
            self.frame_count += 1

            if self.last_frame_time > 0:
                dt = now - self.last_frame_time
                if dt > 0:
                    fps = 1.0 / dt
                    self._fps_history.append(fps)
                    if len(self._fps_history) > 10:
                        self._fps_history.pop(0)
                    self.measured_fps = sum(self._fps_history) / len(self._fps_history)
            self.last_frame_time = now

            # Decode resolution if not yet set or dimensions changed
            try:
                # Fast header decode
                img = Image.open(io.BytesIO(jpeg_bytes))
                self.width, self.height = img.size
            except Exception:
                pass

    def get_latest_jpeg(self) -> Optional[bytes]:
        """Return the newest JPEG bytes without consuming."""
        with self._lock:
            return self._latest_jpeg

    def pop_latest_rgb(self) -> Optional[np.ndarray]:
        """Retrieve and decode the latest RGB image, clearing the unconsumed slot."""
        with self._lock:
            if self._latest_jpeg is None:
                return None
            data = self._latest_jpeg
            self._latest_jpeg = None

        try:
            arr = np.frombuffer(data, dtype=np.uint8)
            bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if bgr is None:
                return None
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            return rgb
        except Exception as exc:
            logger.error("Error decoding JPEG frame: %s", exc)
            return None

    def get_metrics(self) -> dict[str, any]:
        with self._lock:
            return {
                "frame_count": self.frame_count,
                "dropped_count": self.dropped_count,
                "width": self.width,
                "height": self.height,
                "aspect_ratio": f"{self.width}:{self.height}",
                "fps": round(self.measured_fps, 1),
                "age_seconds": round(time.perf_counter() - self.last_frame_time, 2) if self.last_frame_time > 0 else 999.0,
            }
