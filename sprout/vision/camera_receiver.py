from __future__ import annotations

import logging
import sys
import threading
import time
from collections import deque
from typing import Any

import cv2
import numpy as np

logger = logging.getLogger("sprout.camera")


class CameraReceiver:
    """Worker 1: Camera Receiver (Part B & G).

    Receives frames from iPhone or webcam, strictly preserving original aspect ratio
    and resolution without cropping or reducing field of view.
    Maintains a latest-frame buffer and drops stale frames.
    """

    def __init__(self, camera_source: int | str = 0, target_fps: float = 15.0,
                 width: int = 640, height: int = 480):
        self.camera_source = camera_source
        self.target_fps = max(1.0, float(target_fps))
        self.preferred_width = int(width)
        self.preferred_height = int(height)

        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.frame_available = threading.Condition(self.lock)

        self.latest_frame: np.ndarray | None = None
        self.latest_timestamp: float = 0.0
        self.frame_seq: int = 0
        self.dropped_frames: int = 0
        self.actual_width: int = 0
        self.actual_height: int = 0
        self.fps: float = 0.0
        self.latency_ms: float = 0.0
        self.connected: bool = False
        self.error_message: str = ""

        self._fps_times: deque[float] = deque(maxlen=30)
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._run, name="sprout-cam-rx", daemon=True)
        self.thread.start()
        logger.info("Camera receiver worker started for source %s", self.camera_source)

    def stop(self) -> None:
        self.stop_event.set()
        with self.frame_available:
            self.frame_available.notify_all()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2.0)
        logger.info("Camera receiver worker stopped.")

    def push_frame(self, frame: np.ndarray, latency_ms: float = 0.0) -> None:
        """Directly inject a frame from PhoneFrameSource or external stream."""
        now = time.time()
        self._fps_times.append(now)
        if len(self._fps_times) > 1:
            measured_fps = (len(self._fps_times) - 1) / (self._fps_times[-1] - self._fps_times[0])
        else:
            measured_fps = self.target_fps

        with self.frame_available:
            if self.latest_frame is not None:
                self.dropped_frames += 1
            self.latest_frame = frame
            self.latest_timestamp = now
            self.frame_seq += 1
            self.actual_width = frame.shape[1]
            self.actual_height = frame.shape[0]
            self.fps = measured_fps
            self.latency_ms = latency_ms
            self.connected = True
            self.frame_available.notify_all()

    def get_latest_frame(self, copy: bool = False) -> tuple[np.ndarray | None, float, int]:
        """Return (latest_frame, timestamp, sequence_number) non-blockingly."""
        with self.lock:
            frame = self.latest_frame.copy() if (copy and self.latest_frame is not None) else self.latest_frame
            return frame, self.latest_timestamp, self.frame_seq

    def wait_for_new_frame(self, timeout: float = 0.5, last_seq: int = -1) -> tuple[np.ndarray | None, float, int]:
        """Block until a newer frame arrives or timeout occurs."""
        with self.frame_available:
            if self.frame_seq > last_seq and self.latest_frame is not None:
                return self.latest_frame, self.latest_timestamp, self.frame_seq
            self.frame_available.wait(timeout=timeout)
            return self.latest_frame, self.latest_timestamp, self.frame_seq

    def get_status(self) -> dict[str, Any]:
        with self.lock:
            aspect = f"{self.actual_width}:{self.actual_height}" if self.actual_width else "unknown"
            return {
                "connected": self.connected,
                "fps": round(self.fps, 1),
                "resolution": f"{self.actual_width}x{self.actual_height}",
                "aspect_ratio": aspect,
                "latency_ms": round(self.latency_ms, 1),
                "dropped_frames": self.dropped_frames,
                "sequence": self.frame_seq,
                "error": self.error_message,
            }

    @property
    def stats(self) -> dict[str, Any]:
        return self.get_status()

    def _open_capture(self) -> cv2.VideoCapture:
        if isinstance(self.camera_source, int):
            backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
            cap = cv2.VideoCapture(self.camera_source, backend)
        else:
            cap = cv2.VideoCapture(str(self.camera_source))

        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.preferred_width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.preferred_height)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return cap

    def _run(self) -> None:
        interval = 1.0 / self.target_fps
        cap: cv2.VideoCapture | None = None
        consecutive_failures = 0

        while not self.stop_event.is_set():
            if str(self.camera_source).lower() == "phone":
                try:
                    from sprout.server.ws_phone import global_frame_source
                    frame_rgb = global_frame_source.pop_latest_rgb()
                    if frame_rgb is not None:
                        # Convert RGB to BGR for standard OpenCV receiver compatibility
                        frame_bgr = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)
                        self.push_frame(frame_bgr)
                    else:
                        time.sleep(0.02)
                except Exception as exc:
                    time.sleep(0.05)
                continue

            if cap is None or not cap.isOpened():
                try:
                    cap = self._open_capture()
                    if not cap.isOpened():
                        with self.lock:
                            self.connected = False
                            self.error_message = f"Cannot open camera {self.camera_source}"
                        time.sleep(1.0)
                        continue
                    else:
                        with self.lock:
                            self.connected = True
                            self.actual_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                            self.actual_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                            self.error_message = ""
                        logger.info("Camera connected (%dx%d)", self.actual_width, self.actual_height)
                except Exception as exc:
                    with self.lock:
                        self.connected = False
                        self.error_message = str(exc)
                    time.sleep(1.0)
                    continue

            t_start = time.perf_counter()
            ok, frame = cap.read()
            t_read = time.perf_counter()
            latency = (t_read - t_start) * 1000.0

            if not ok or frame is None:
                consecutive_failures += 1
                if consecutive_failures >= 5:
                    with self.lock:
                        self.connected = False
                    cap.release()
                    cap = None
                    time.sleep(0.5)
                continue

            consecutive_failures = 0
            now = time.time()
            self._fps_times.append(now)

            if len(self._fps_times) > 1:
                measured_fps = (len(self._fps_times) - 1) / (self._fps_times[-1] - self._fps_times[0])
            else:
                measured_fps = self.target_fps

            with self.frame_available:
                if self.latest_frame is not None:
                    self.dropped_frames += 1  # Previous unconsumed frame dropped
                self.latest_frame = frame
                self.latest_timestamp = now
                self.frame_seq += 1
                self.actual_width = frame.shape[1]
                self.actual_height = frame.shape[0]
                self.fps = measured_fps
                self.latency_ms = latency
                self.connected = True
                self.frame_available.notify_all()

            elapsed = time.perf_counter() - t_start
            sleep_time = interval - elapsed
            if sleep_time > 0.001:
                time.sleep(sleep_time)

        if cap is not None:
            cap.release()
