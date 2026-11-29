"""Drives and Motivational Arbitration for Sprout Robot."""

from __future__ import annotations

import time
from typing import Any

from sprout.brain.world_state import WorldState


class DriveEvaluator:
    """Evaluates sensory inputs and internal timers to compute primary drive states."""

    def __init__(
        self,
        water_low_pct: float = 30.0,
        water_ok_pct: float = 40.0,
        sun_dwell_seconds: float = 5.0,
        sun_decay_seconds: float = 120.0,
        lonely_after_seconds: float = 30.0,
        light_threshold: float = 0.55,
    ) -> None:
        self.water_low_pct = water_low_pct
        self.water_ok_pct = water_ok_pct
        self.sun_dwell_seconds = sun_dwell_seconds
        self.sun_decay_seconds = sun_decay_seconds
        self.lonely_after_seconds = lonely_after_seconds
        self.light_threshold = light_threshold

        self._last_tick = time.time()
        self._subject_cooldowns: dict[str, float] = {}

    def update_drives(self, ws: WorldState, dt: float) -> None:
        now = time.time()

        # 1. Environment Mode resolution
        if ws.environment_mode == "force_on":
            ws.is_day = True
            ws.is_night = False
        elif ws.environment_mode == "force_off":
            ws.is_day = False
            ws.is_night = True
        else:  # AUTO
            # Threshold analog light level
            ws.is_day = ws.light_level >= self.light_threshold
            ws.is_night = not ws.is_day

        # 2. Moisture Hysteresis resolution
        effective_pct = ws.moisture_pct
        if ws.water_mode == "FORCE_DRY":
            effective_pct = 15.0
        elif ws.water_mode == "FORCE_WET":
            effective_pct = 85.0

        if effective_pct <= self.water_low_pct:
            ws.is_thirsty = True
        elif effective_pct >= self.water_ok_pct:
            ws.is_thirsty = False

        # 3. Sunlight Decay
        if ws.sun_satisfied and self.sun_decay_seconds > 0:
            if (now - ws.sun_sat_timestamp) > self.sun_decay_seconds:
                ws.sun_satisfied = False
                ws.sun_dwell_remaining_s = self.sun_dwell_seconds

        # 4. Loneliness Tracking
        if ws.humans_detected:
            ws.last_human_seen_time = now
            ws.loneliness_timer_s = 0.0
        else:
            ws.loneliness_timer_s = now - ws.last_human_seen_time

    def is_subject_on_cooldown(self, subject_id: str, cooldown_s: float = 30.0) -> bool:
        now = time.time()
        last_seen = self._subject_cooldowns.get(subject_id, 0.0)
        return (now - last_seen) < cooldown_s

    def mark_subject_analyzed(self, subject_id: str) -> None:
        self._subject_cooldowns[subject_id] = time.time()
