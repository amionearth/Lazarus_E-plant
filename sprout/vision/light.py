from __future__ import annotations

import time
from typing import Any

import cv2
import numpy as np


class LightIntelligence:
    """Independent continuous OpenCV Light Intelligence worker (Part C).

    Finds bright light sources, centroids, relative intensity, and generates
    heatmaps without classifying sun or calling VLM/LLM.
    """

    def __init__(self, threshold: int = 220, min_pixels: int = 5,
                 heatmap_alpha: float = 0.45, process_width: int = 320):
        self.threshold = int(threshold)
        self.min_pixels = max(1, int(min_pixels))
        self.heatmap_alpha = float(heatmap_alpha)
        self.process_width = max(160, int(process_width))

    def analyze(self, frame: np.ndarray) -> dict[str, Any]:
        """Analyze brightness, detect distinct light sources, calculate centroids and intensities."""
        h, w = frame.shape[:2]
        if h == 0 or w == 0:
            return {
                "timestamp": time.time(),
                "light_sources": [],
                "brightest_source": None,
                "overall_light_level": 0.0,
            }

        # Downscale for ultra-fast vectorized analysis while strictly preserving aspect ratio
        scale = self.process_width / float(w)
        proc_h = max(1, int(round(h * scale)))
        small = cv2.resize(frame, (self.process_width, proc_h), interpolation=cv2.INTER_AREA)

        # Vectorized grayscale conversion
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        overall_light = float(np.mean(gray) / 255.0)

        # Gaussian blur to smooth sensor noise and identify smooth luminous centers
        blurred = cv2.GaussianBlur(gray, (7, 7), 0)

        # Brightness thresholding
        _, thresh = cv2.threshold(blurred, self.threshold, 255, cv2.THRESH_BINARY)

        # Connected components to separate distinct light sources
        count, labels, stats, centroids = cv2.connectedComponentsWithStats(thresh, connectivity=8)

        light_sources: list[dict[str, Any]] = []
        brightest_id: str | None = None
        max_intensity = -1.0

        candidates = []
        for i in range(1, count):
            area = int(stats[i, cv2.CC_STAT_AREA])
            if area >= self.min_pixels:
                candidates.append((i, area))

        # Sort candidates by area descending
        candidates.sort(key=lambda item: item[1], reverse=True)
        max_area = float(candidates[0][1]) if candidates else 1.0

        for idx, (comp_idx, area) in enumerate(candidates[:8]):
            cx, cy = centroids[comp_idx]
            norm_cx = float(np.clip(cx / float(self.process_width), 0.0, 1.0))
            norm_cy = float(np.clip(cy / float(proc_h), 0.0, 1.0))

            # Calculate peak and mean intensity inside component
            comp_mask = (labels == comp_idx)
            peak_val = float(np.max(gray[comp_mask])) if np.any(comp_mask) else float(self.threshold)
            norm_intensity = float(np.clip(peak_val / 255.0, 0.0, 1.0))
            rel_size = float(np.clip(area / max_area, 0.05, 1.0))

            source_id = f"light_{idx + 1}"
            source_data = {
                "id": source_id,
                "center_x": round(norm_cx, 3),
                "center_y": round(norm_cy, 3),
                "intensity": round(norm_intensity, 3),
                "relative_size": round(rel_size, 3),
            }
            light_sources.append(source_data)

            if norm_intensity > max_intensity:
                max_intensity = norm_intensity
                brightest_id = source_id

        return {
            "timestamp": time.time(),
            "light_sources": light_sources,
            "brightest_source": brightest_id,
            "overall_light_level": round(overall_light, 3),
        }

    def draw_overlay(self, frame: np.ndarray, light_data: dict[str, Any],
                     show_heatmap: bool = True, show_markers: bool = True) -> np.ndarray:
        return self.draw_visualization(frame, light_data, show_heatmap=show_heatmap)

    def draw_visualization(self, frame: np.ndarray, light_data: dict[str, Any],
                           show_heatmap: bool = True) -> np.ndarray:
        """Render heatmap overlay and dynamic intensity-scaled light markers on frame."""
        out = frame.copy()
        h, w = out.shape[:2]

        if show_heatmap:
            # Efficient vectorized heatmap from grayscale
            small_gray = cv2.cvtColor(cv2.resize(frame, (160, max(1, int(160 * h / w))), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
            heatmap_small = cv2.applyColorMap(small_gray, cv2.COLORMAP_INFERNO)
            heatmap_full = cv2.resize(heatmap_small, (w, h), interpolation=cv2.INTER_LINEAR)
            cv2.addWeighted(heatmap_full, self.heatmap_alpha, out, 1.0 - self.heatmap_alpha, 0, out)

        sources = light_data.get("light_sources", [])
        brightest = light_data.get("brightest_source")

        for src in sources:
            cx = int(src["center_x"] * w)
            cy = int(src["center_y"] * h)
            intensity = float(src.get("intensity", 0.5))
            is_brightest = (src["id"] == brightest)

            # Radius scaled according to intensity (Part C: display a dot scaled according to intensity)
            base_radius = int(6 + 18 * intensity)
            color = (0, 240, 255) if is_brightest else (0, 180, 255)

            # Draw outer glow & inner core
            cv2.circle(out, (cx, cy), base_radius + 4, (0, 80, 255), 1, cv2.LINE_AA)
            cv2.circle(out, (cx, cy), base_radius, color, -1, cv2.LINE_AA)
            cv2.circle(out, (cx, cy), max(2, base_radius // 3), (255, 255, 255), -1, cv2.LINE_AA)

            if is_brightest:
                cv2.circle(out, (cx, cy), base_radius + 9, (50, 255, 100), 2, cv2.LINE_AA)

            # Text label
            label = f"{src['id']} ({int(intensity * 100)}%)"
            cv2.putText(out, label, (max(8, cx - 35), max(20, cy - base_radius - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 255, 255), 1, cv2.LINE_AA)

        # Summary HUD overlay
        count_text = f"LIGHT SOURCES: {len(sources)} | BRIGHTEST: {brightest or 'none'} | LEVEL: {int(light_data.get('overall_light_level', 0) * 100)}%"
        cv2.putText(out, count_text, (10, h - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 240, 100), 1, cv2.LINE_AA)

        return out
