from __future__ import annotations

import logging
import os
from pathlib import Path
from time import monotonic, perf_counter
from typing import Any

import cv2
import numpy as np
from PIL import Image

from .common import ROOT
from .mirage_detector import MiragePerception
from .light import LightIntelligence

logger = logging.getLogger("sprout.detector")


class Detector:
    """Perception detector wrapping Cactus Mirage as primary with YOLO fallback."""

    def __init__(self, config: dict[str, Any]):
        self.config = config
        self.settings = config.get("detector", {})
        mirage_cfg = config.get("models", {}).get("mirage", {})
        self.use_mirage = mirage_cfg.get("enabled", True) and config["models"]["detector"].get("primary", "mirage") == "mirage"

        self.mirage: MiragePerception | None = None
        if self.use_mirage:
            threads = int(mirage_cfg.get("threads", self.settings.get("torch_threads", 2)))
            conf = float(mirage_cfg.get("conf", self.settings.get("confidence", 0.25)))
            self.mirage = MiragePerception(threads=threads, min_confidence=conf)
            if not self.mirage.is_available():
                logger.warning("Cactus Mirage requested but unavailable; falling back to YOLO detector.")
                self.use_mirage = False

        self.light_intel = LightIntelligence(
            threshold=int(self.settings.get("light_threshold", 220)),
            min_pixels=int(self.settings.get("light_min_pixels", 5)),
        )

        self.yolo_model = None
        self.weights_used = ""
        # Initialize YOLO if needed as fallback or primary
        if not self.use_mirage:
            self._init_yolo()

    def _init_yolo(self) -> None:
        spec = self.config["models"]["detector"]
        self.weights_dir = ROOT / "weights"
        self.weights_dir.mkdir(exist_ok=True)
        os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".ultralytics"))
        os.environ.setdefault("YOLO_VERBOSE", "False")
        try:
            import torch
            torch.set_num_threads(max(1, int(self.settings.get("torch_threads", 2))))
        except ImportError:
            pass
        cv2.setNumThreads(1)
        try:
            from ultralytics import YOLO, settings
            settings.update({"sync": False})
            failures: list[str] = []
            for candidate in (spec.get("primary_weights"), spec.get("fallback_weights")):
                if not candidate:
                    continue
                path = self.weights_dir / str(candidate)
                try:
                    self.yolo_model = YOLO(str(path))
                    self.weights_used = str(path)
                    break
                except Exception as exc:
                    failures.append(f"{candidate}: {exc}")
        except Exception as exc:
            logger.warning("YOLO could not be loaded: %s", exc)

    def detect(self, image: str | Path | np.ndarray | Image.Image, *, include_light: bool = True) -> dict[str, Any]:
        frame = self._bgr(image)

        # Primary perception path: Cactus Mirage
        use_mirage = getattr(self, "use_mirage", False)
        mirage = getattr(self, "mirage", None)
        if use_mirage and mirage and mirage.is_available():
            try:
                res = mirage.detect(frame)
                selected = res["detections"]
                light = self.bright_blob(frame) if include_light else {
                    "detected": False, "blob": None, "mean_brightness": None, "is_dark": None
                }
                return {
                    "detections": selected,
                    "all_objects": res.get("all_detections", []),
                    "scene": res.get("scene", {}),
                    "model": "Cactus Mirage",
                    "sun": light,
                    "frame": frame
                }
            except Exception as exc:
                logger.warning("Mirage inference error: %s; falling back to YOLO", exc)

        # Fallback perception path: YOLO
        yolo_model = getattr(self, "yolo_model", getattr(self, "model", None))
        if yolo_model is None:
            self._init_yolo()
            yolo_model = getattr(self, "yolo_model", getattr(self, "model", None))

        detector = getattr(self, "settings", {})
        config = getattr(self, "config", {})
        classes = [int(class_id) for class_id in config.get("models", {}).get("detector", {}).get("classes", [0, 58])]
        fallback_confidence = float(detector.get("confidence", 0.5))
        class_thresholds = {
            0: float(detector.get("person_confidence", fallback_confidence)),
            58: float(detector.get("plant_confidence", fallback_confidence)),
        }
        inference_floor = min([fallback_confidence,
                               *(class_thresholds.get(class_id, fallback_confidence) for class_id in classes)])
        result = yolo_model.predict(source=frame, imgsz=int(detector.get("imgsz", 416)),
                                    conf=inference_floor,
                                    classes=classes,
                                    device="cpu", verbose=False)[0]
        detections: list[dict[str, Any]] = []
        names = result.names
        boxes = result.boxes
        if boxes is not None:
            for box in boxes:
                cls_id = int(box.cls.item())
                confidence = float(box.conf.item())
                if confidence < class_thresholds.get(cls_id, fallback_confidence):
                    continue
                detections.append({"class_id": cls_id, "label": str(names.get(cls_id, cls_id)),
                                   "confidence": confidence,
                                   "xyxy": [float(v) for v in box.xyxy[0].tolist()]})
        per_class = int(detector.get("max_per_class", 2))
        selected: list[dict[str, Any]] = []
        for class_id in classes:
            group = sorted((d for d in detections if d["class_id"] == int(class_id)),
                           key=lambda d: d["confidence"], reverse=True)
            selected.extend(group[:per_class])
        light = self.bright_blob(frame) if include_light else {
            "detected": False, "blob": None, "mean_brightness": None, "is_dark": None}
        return {"detections": selected, "sun": light, "frame": frame, "model": "YOLO"}

    @staticmethod
    def _bgr(image: str | Path | np.ndarray | Image.Image) -> np.ndarray:
        if isinstance(image, (str, Path)):
            frame = cv2.imread(str(image))
            if frame is None:
                raise ValueError(f"Could not read image: {image}")
            return frame
        if isinstance(image, Image.Image):
            return cv2.cvtColor(np.array(image.convert("RGB")), cv2.COLOR_RGB2BGR)
        if image.ndim == 2:
            return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
        return image.copy()

    def bright_blob(self, frame: np.ndarray) -> dict[str, Any]:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        mean = float(gray.mean())
        # Detect compact or broad luminous patches (sun, bulbs, torches, flashlights).
        # Keep pixels unblurred so small emitters are not erased by smoothing.
        threshold = int(self.settings.get("light_threshold", self.settings.get("bright_threshold", 220)))
        mask = cv2.compare(gray, threshold, cv2.CMP_GE)
        count, _, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
        frame_area = max(1, frame.shape[0] * frame.shape[1])
        min_ratio = float(self.settings.get("light_min_area_ratio",
                                            self.settings.get("bright_min_area_ratio", 0.00002)))
        min_pixels = max(1, int(self.settings.get("light_min_pixels", 5)))
        min_area = max(min_pixels, int(frame_area * min_ratio))
        candidates = [i for i in range(1, count) if int(stats[i, cv2.CC_STAT_AREA]) >= min_area]
        blob = None
        if candidates:
            # A single strongest region represents the unified light trigger even if
            # multiple bulbs, reflections, or bright patches are visible.
            index = max(candidates, key=lambda i: int(stats[i, cv2.CC_STAT_AREA]))
            x = float(centroids[index][0])
            third = frame.shape[1] / 3
            direction = "left" if x < third else "right" if x >= 2 * third else "centre"
            blob = {"x": x, "direction": direction,
                    "area_ratio": float(stats[index, cv2.CC_STAT_AREA] / frame_area),
                    "peak_brightness": int(gray[stats[index, cv2.CC_STAT_TOP]:stats[index, cv2.CC_STAT_TOP] + stats[index, cv2.CC_STAT_HEIGHT],
                                                  stats[index, cv2.CC_STAT_LEFT]:stats[index, cv2.CC_STAT_LEFT] + stats[index, cv2.CC_STAT_WIDTH]].max())}
        return {"detected": blob is not None, "blob": blob, "mean_brightness": mean,
                "is_dark": mean < float(self.settings.get("dark_mean_threshold", 60))}

    def crop(self, frame: np.ndarray, box: list[float] | None = None) -> Image.Image:
        height, width = frame.shape[:2]
        max_side = int(self.settings.get("crop_max_side", 448))
        if box is None:
            crop = frame
        else:
            pad = float(self.settings.get("crop_padding", 0.10))
            x1, y1, x2, y2 = box
            dx, dy = (x2 - x1) * pad, (y2 - y1) * pad
            left = max(0, int(x1 - dx)); top = max(0, int(y1 - dy))
            right = min(width, int(x2 + dx)); bottom = min(height, int(y2 + dy))
            crop = frame[top:bottom, left:right]
        if crop.size == 0:
            crop = frame
        h, w = crop.shape[:2]
        scale = max_side / max(h, w)
        resized = cv2.resize(crop, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
        return Image.fromarray(cv2.cvtColor(resized, cv2.COLOR_BGR2RGB))


class IntervalGate:
    """Return true immediately, then no more often than the configured interval."""
    def __init__(self, interval_seconds: float):
        self.interval_seconds = max(0.1, float(interval_seconds))
        self.last_run: float | None = None

    def due(self, now: float | None = None) -> bool:
        now = monotonic() if now is None else now
        if self.last_run is None or now - self.last_run >= self.interval_seconds:
            self.last_run = now
            return True
        return False


class TriggerTracker:
    """N-consecutive-frame trigger tracker with per-class cooldown."""
    def __init__(self, stable_frames: int = 5, cooldown_seconds: float = 30.0,
                 stable_frames_by_label: dict[str, int] | None = None):
        self.stable_frames = stable_frames
        self.cooldown_seconds = cooldown_seconds
        self.stable_frames_by_label = {key: max(1, int(value))
                                       for key, value in (stable_frames_by_label or {}).items()}
        self.streaks: dict[str, int] = {}
        self.last_trigger: dict[str, float] = {}
        self.ready: set[str] = set()

    def update(self, present: set[str], now: float | None = None) -> list[str]:
        now = monotonic() if now is None else now
        for label in set(self.streaks) | present:
            self.streaks[label] = self.streaks.get(label, 0) + 1 if label in present else 0
        priority = {"human": 0, "plant": 1, "sun": 2}
        for label in sorted(present, key=lambda x: priority.get(x, 99)):
            required = self.stable_frames_by_label.get(label, self.stable_frames)
            if self.streaks.get(label, 0) < required or label in self.ready:
                continue
            if now - self.last_trigger.get(label, -1e9) < self.cooldown_seconds:
                continue
            self.ready.add(label)
            return [label]
        return []

    def acknowledge(self, label: str, now: float | None = None) -> None:
        self.ready.discard(label)
        self.last_trigger[label] = monotonic() if now is None else now

    def defer(self, label: str) -> None:
        """Allow the same stable detection to be retried when a bounded queue is full."""
        self.ready.discard(label)
