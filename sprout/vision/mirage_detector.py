from __future__ import annotations

import logging
import os
import time
from typing import Any

import cv2
import numpy as np
from PIL import Image

logger = logging.getLogger("sprout.mirage")


class MiragePerception:
    """Primary visual perception worker using Cactus Mirage (Part A & B).

    Detects people, plants, and scene objects with locations, confidences,
    and structured visual observations.
    """

    HUMAN_KEYWORDS = {"person", "human", "man", "woman", "child", "boy", "girl", "face"}
    PLANT_KEYWORDS = {"plant", "potted plant", "houseplant", "flower", "leaf", "flora",
                      "tree", "fern", "succulent", "bush", "herb"}

    def __init__(self, threads: int = 2, min_confidence: float = 0.25):
        self.threads = max(1, int(threads))
        self.min_confidence = float(min_confidence)
        self.model = None
        self._init_mirage()

    def _init_mirage(self) -> None:
        try:
            import cactus
            try:
                cactus.set_threads(self.threads)
            except Exception:
                pass
            self.model = cactus.Mirage()
            logger.info("Cactus Mirage primary perception worker initialized successfully (threads=%d).", self.threads)
        except Exception as exc:
            logger.warning("Cactus Mirage failed to initialize: %s", exc)
            self.model = None

    def is_available(self) -> bool:
        return self.model is not None

    @property
    def cactus_available(self) -> bool:
        return self.is_available()

    def describe(self, image: np.ndarray | Image.Image) -> dict[str, Any]:
        return self.detect(image)

    def detect(self, image: np.ndarray | Image.Image) -> dict[str, Any]:
        """Run Mirage on input frame and extract standardized human/plant detections and scene details."""
        if not self.is_available():
            raise RuntimeError("Cactus Mirage is not available.")

        # Ensure uint8 RGB array
        if isinstance(image, Image.Image):
            rgb = np.array(image.convert("RGB"), dtype=np.uint8)
        elif image.ndim == 3 and image.shape[2] == 3:
            rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        else:
            raise ValueError("Expected 3-channel RGB/BGR image array or PIL Image")

        h, w = rgb.shape[:2]
        t0 = time.perf_counter()

        # Call native cactus.Mirage describe with objects and scene sections
        result = self.model.describe(rgb, sections=["objects", "scene"])
        latency = time.perf_counter() - t0

        raw_objects = result.get("objects", [])
        raw_scene = result.get("scene", {})

        detections: list[dict[str, Any]] = []
        humans_found = 0
        plants_found = 0

        for obj in raw_objects:
            name = str(obj.get("name", "")).strip().lower()
            score = float(obj.get("score", 0.0))
            if score < self.min_confidence:
                continue

            bbox_raw = obj.get("bbox", [0, 0, 1000, 1000])
            # Mirage bbox: [xmin, ymin, xmax, ymax] scaled 0..1000
            xmin, ymin, xmax, ymax = [float(v) for v in bbox_raw]

            # Normalize to 0.0..1.0
            norm_x1 = max(0.0, min(1.0, xmin / 1000.0))
            norm_y1 = max(0.0, min(1.0, ymin / 1000.0))
            norm_x2 = max(0.0, min(1.0, xmax / 1000.0))
            norm_y2 = max(0.0, min(1.0, ymax / 1000.0))

            # Pixel bounding box [x1, y1, x2, y2]
            px_x1 = norm_x1 * w
            px_y1 = norm_y1 * h
            px_x2 = norm_x2 * w
            px_y2 = norm_y2 * h

            cx = (norm_x1 + norm_x2) / 2.0
            cy = (norm_y1 + norm_y2) / 2.0

            is_human = any(k in name for k in self.HUMAN_KEYWORDS)
            is_plant = any(k in name for k in self.PLANT_KEYWORDS)

            if is_human:
                class_id = 0
                label = "person"
                humans_found += 1
            elif is_plant:
                class_id = 58
                label = "potted plant"
                plants_found += 1
            else:
                class_id = -1
                label = name

            detections.append({
                "class_id": class_id,
                "label": label,
                "confidence": round(score, 3),
                "xyxy": [round(px_x1, 1), round(px_y1, 1), round(px_x2, 1), round(px_y2, 1)],
                "normalized_bbox": [round(norm_x1, 3), round(norm_y1, 3), round(norm_x2, 3), round(norm_y2, 3)],
                "center": (round(cx, 3), round(cy, 3)),
                "position": obj.get("position", "center"),
                "mirage_name": name,
                "attributes": obj.get("description", {}),
            })

        # Filter primary subjects (humans and plants) prioritized
        primary_detections = [d for d in detections if d["class_id"] in {0, 58}]

        summary_parts = [f"{k}: {v}" for k, v in raw_scene.items() if isinstance(raw_scene, dict)]
        scene_summary = "; ".join(summary_parts) if summary_parts else (str(raw_scene) if raw_scene else "")
        scene_setting = raw_scene.get("setting", "") if isinstance(raw_scene, dict) else ""
        scene_lighting = raw_scene.get("lighting", "") if isinstance(raw_scene, dict) else ""

        return {
            "model": "Cactus Mirage",
            "latency_seconds": round(latency, 3),
            "detections": primary_detections,
            "all_detections": detections,
            "scene": raw_scene,
            "scene_summary": scene_summary,
            "scene_setting": scene_setting,
            "scene_lighting": scene_lighting,
            "humans_count": humans_found,
            "plants_count": plants_found,
            "success": True,
        }

    def crop(self, frame: np.ndarray, box: list[float] | None = None) -> Image.Image:
        height, width = frame.shape[:2]
        max_side = 448
        if box is None:
            crop = frame
        else:
            pad = 0.10
            x1, y1, x2, y2 = box
            dx, dy = (x2 - x1) * pad, (y2 - y1) * pad
            left = max(0, int(x1 - dx))
            top = max(0, int(y1 - dy))
            right = min(width, int(x2 + dx))
            bottom = min(height, int(y2 + dy))
            crop = frame[top:bottom, left:right]
        if crop.size == 0:
            crop = frame
        h, w = crop.shape[:2]
        scale = max_side / max(h, w)
        resized = cv2.resize(crop, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
        return Image.fromarray(cv2.cvtColor(resized, cv2.COLOR_BGR2RGB))
