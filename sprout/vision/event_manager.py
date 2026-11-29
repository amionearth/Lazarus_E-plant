from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Any


@dataclass
class SubjectTrack:
    track_id: str
    class_id: int
    label: str
    first_seen: float
    last_seen: float
    last_center: tuple[float, float]
    last_dispatched: float
    consecutive_stable: int
    is_moving_rapidly: bool


class EventManager:
    """Detection stability, movement checks, and event dispatch manager (Part B & D).

    Prevents expensive VLM analysis when subjects are moving rapidly, enforces
    stability thresholds, and manages per-subject cooldowns.
    """

    def __init__(self, stability_seconds: float = 0.5, movement_threshold: float = 0.18,
                 cooldown_seconds: float = 20.0, human_fast_greeting: bool = True):
        self.stability_seconds = float(stability_seconds)
        self.movement_threshold = float(movement_threshold)
        self.cooldown_seconds = float(cooldown_seconds)
        self.human_fast_greeting = bool(human_fast_greeting)
        self.tracks: dict[str, SubjectTrack] = {}
        self.subject_counters = {"human": 0, "plant": 0}

    def process_detections(self, detections: list[dict[str, Any]],
                           now: float | None = None) -> list[dict[str, Any]]:
        """Evaluate detections against movement thresholds and stability gates.

        Returns qualifying events to trigger VLM or immediate greeting.
        """
        now = time.time() if now is None else now
        events: list[dict[str, Any]] = []
        active_ids = set()

        for det in detections:
            class_id = det["class_id"]
            if class_id not in {0, 58}:
                continue
            kind = "human" if class_id == 0 else "plant"
            center = det.get("center", (0.5, 0.5))

            # Match to existing track by proximity or create new track
            matched_id = None
            min_dist = float("inf")
            for tid, track in self.tracks.items():
                if track.class_id == class_id and (now - track.last_seen < 3.0):
                    dist = math.hypot(center[0] - track.last_center[0], center[1] - track.last_center[1])
                    if dist < min_dist and dist < 0.45:
                        min_dist = dist
                        matched_id = tid

            if matched_id is None:
                self.subject_counters[kind] += 1
                track_id = f"{kind}_{self.subject_counters[kind]}"
                track = SubjectTrack(
                    track_id=track_id,
                    class_id=class_id,
                    label=kind,
                    first_seen=now,
                    last_seen=now,
                    last_center=center,
                    last_dispatched=-1e9,
                    consecutive_stable=1,
                    is_moving_rapidly=False,
                )
                self.tracks[track_id] = track
            else:
                track_id = matched_id
                track = self.tracks[track_id]
                dist = math.hypot(center[0] - track.last_center[0], center[1] - track.last_center[1])
                dt = max(0.001, now - track.last_seen)
                speed = dist / dt

                # Rapid movement rule: only genuine rapid movement resets stability
                if dist > self.movement_threshold or speed > 0.85:
                    track.is_moving_rapidly = True
                    track.first_seen = now  # Reset stability timer
                    track.consecutive_stable = 0
                else:
                    track.is_moving_rapidly = False
                    track.consecutive_stable += 1

                track.last_seen = now
                track.last_center = center

            active_ids.add(track_id)

            # Check stability duration & cooldown gate
            stable_duration = now - track.first_seen
            since_dispatched = now - track.last_dispatched

            if (not track.is_moving_rapidly and
                    stable_duration >= self.stability_seconds and
                    since_dispatched >= self.cooldown_seconds):

                track.last_dispatched = now
                event = {
                    "event_id": f"evt_{int(now * 1000)}",
                    "trigger": kind,
                    "kind": kind,
                    "subject_id": track.track_id,
                    "detection": det,
                    "detected_at": now,
                    "fast_greeting_eligible": (kind == "human" and self.human_fast_greeting and since_dispatched > 1e8),
                    "stable_duration": round(stable_duration, 2),
                }
                events.append(event)

        # Cleanup very stale tracks (> 15 seconds not seen)
        stale = [tid for tid, t in self.tracks.items() if now - t.last_seen > 15.0]
        for tid in stale:
            del self.tracks[tid]

        return events
