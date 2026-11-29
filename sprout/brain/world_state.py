"""WorldState: Central state container for environmental telemetry, perceptions, and robot status."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class WorldState:
    # System & Safety
    behavior_state: str = "BOOT"
    is_armed: bool = False
    is_estop: bool = False
    mission_active: bool = False
    last_motor_action: str = "S"
    decision_reason: str = "Initializing"
    recent_decisions: list[dict[str, Any]] = field(default_factory=list)

    # Environment & Modes
    environment_mode: str = "AUTO"  # AUTO, force_on (Day), force_off (Night)
    water_mode: str = "AUTO"        # AUTO, FORCE_DRY, FORCE_WET
    is_day: bool = True
    is_night: bool = False

    # Environmental Telemetry
    moisture_raw: int = 2000
    moisture_pct: float = 55.0
    is_thirsty: bool = False
    distance_cm: float = 150.0
    ldr_a1: int = 2000
    ldr_a2: int = 2000
    light_level: float = 0.5
    light_direction_error: float = 0.0  # -1.0 left, 0.0 center, +1.0 right
    telemetry_age_s: float = 0.0
    telemetry_stale: bool = False

    # Sun Seeking Drive
    sun_satisfied: bool = False
    sun_dwell_remaining_s: float = 5.0
    sun_sat_timestamp: float = 0.0

    # Vision Perceptions
    humans_detected: list[dict[str, Any]] = field(default_factory=list)
    plants_detected: list[dict[str, Any]] = field(default_factory=list)
    brightest_light_x: float = 0.5
    brightest_light_intensity: float = 0.0
    current_target_id: Optional[str] = None
    last_human_seen_time: float = field(default_factory=time.time)
    loneliness_timer_s: float = 0.0

    # Dialogue & Voice
    is_speaking: bool = False
    is_listening: bool = False
    current_dialogue: str = ""
    current_emotion: str = "idle"
    dialogue_history: list[str] = field(default_factory=list)

    def log_decision(self, state: str, action: str, reason: str) -> None:
        self.behavior_state = state
        self.last_motor_action = action
        self.decision_reason = reason
        entry = {
            "time": round(time.time(), 1),
            "state": state,
            "action": action,
            "reason": reason,
        }
        self.recent_decisions.append(entry)
        if len(self.recent_decisions) > 10:
            self.recent_decisions.pop(0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "behavior_state": self.behavior_state,
            "is_armed": self.is_armed,
            "is_estop": self.is_estop,
            "mission_active": self.mission_active,
            "last_motor_action": self.last_motor_action,
            "decision_reason": self.decision_reason,
            "environment_mode": self.environment_mode,
            "water_mode": self.water_mode,
            "is_day": self.is_day,
            "is_thirsty": self.is_thirsty,
            "moisture_pct": round(self.moisture_pct, 1),
            "distance_cm": round(self.distance_cm, 1),
            "light_level": round(self.light_level, 2),
            "light_direction_error": round(self.light_direction_error, 2),
            "sun_satisfied": self.sun_satisfied,
            "sun_dwell_remaining_s": round(self.sun_dwell_remaining_s, 1),
            "loneliness_timer_s": round(self.loneliness_timer_s, 1),
            "current_emotion": self.current_emotion,
            "current_dialogue": self.current_dialogue,
            "humans_count": len(self.humans_detected),
            "plants_count": len(self.plants_detected),
            "recent_decisions": self.recent_decisions,
        }
