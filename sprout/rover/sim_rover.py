"""SimRover: Physics-based 2D simulated rover adhering to identical EspRoverClient interface."""

from __future__ import annotations

import asyncio
import logging
import math
import time
from typing import Any, Optional

from sprout.rover.calibration import SensorCalibrator

logger = logging.getLogger("sprout.sim_rover")


class SimRover:
    """Simulated rover implementing the exact public interface of EspRoverClient."""

    def __init__(
        self,
        arena_width: float = 300.0,
        arena_height: float = 300.0,
        calibrator: Optional[SensorCalibrator] = None,
    ) -> None:
        self.arena_width = arena_width
        self.arena_height = arena_height
        self.calibrator = calibrator or SensorCalibrator()

        # Pose in cm and degrees (0 deg = facing +X right, 90 deg = facing +Y up)
        self.x = arena_width / 2.0
        self.y = arena_height / 2.0
        self.heading = 90.0

        # Virtual Sun Lamp position in cm
        self.sun_x = arena_width * 0.8
        self.sun_y = arena_height * 0.8
        self.sun_enabled = True

        # Virtual Soil Moisture
        self.sim_moisture_pct = 65.0

        # Virtual Obstacles: list of (x, y, radius)
        self.obstacles: list[tuple[float, float, float]] = [
            (arena_width * 0.3, arena_height * 0.7, 15.0),
            (arena_width * 0.7, arena_height * 0.3, 20.0),
        ]

        # Rover State
        self.is_armed = False
        self.is_estop = False
        self.connected = True
        self.current_direction = "S"
        self.current_speed = 200

        # Movement physics
        self.linear_speed_cm_s = 25.0
        self.turn_speed_deg_s = 60.0
        self.sonar_override: Optional[float] = None

        # Telemetry
        self.latest_telemetry: dict[str, Any] = {}
        self.last_telemetry_time = time.time()
        self.info_data: dict[str, Any] = {
            "fw": "sprout-sim",
            "mode": "SIMULATION",
            "ip": "127.0.0.1",
            "uptime_ms": 0,
            "watchdog_ms": 1200,
        }

        self._running = False
        self._update_task: Optional[asyncio.Task] = None
        self._last_update_time = time.perf_counter()

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._last_update_time = time.perf_counter()
        self._update_task = asyncio.create_task(self._simulation_loop())
        logger.info("SimRover initialized (Motors initially DISARMED).")

    async def stop(self) -> None:
        self._running = False
        self.is_armed = False
        self.current_direction = "S"
        if self._update_task:
            self._update_task.cancel()
            self._update_task = None
        logger.info("SimRover stopped.")

    def arm(self) -> None:
        if self.is_estop:
            logger.warning("Cannot ARM simulated rover while E-STOP is active.")
            return
        self.is_armed = True
        logger.info("SIMULATED ROVER ARMED.")

    def disarm(self) -> None:
        self.is_armed = False
        self.current_direction = "S"
        logger.info("SIMULATED ROVER DISARMED.")

    def emergency_stop(self) -> None:
        self.is_estop = True
        self.is_armed = False
        self.current_direction = "S"
        logger.warning("SIMULATED ROVER EMERGENCY STOP ACTIVATED.")

    def reset_estop(self) -> None:
        self.is_estop = False
        self.is_armed = False
        logger.info("SIMULATED ROVER E-STOP CLEARED.")

    async def set_speed(self, speed: int) -> bool:
        self.current_speed = max(0, min(255, speed))
        return True

    async def move(self, direction: str) -> bool:
        direction = direction.upper()
        if direction not in ("F", "B", "L", "R", "S"):
            return False

        if direction != "S":
            if self.is_estop or not self.is_armed:
                return False
            # Check obstacle stop in front
            if direction == "F" and self.latest_telemetry.get("dist", 100.0) < 20.0:
                logger.warning("SimRover forward movement blocked by obstacle (<20cm).")
                return False

        self.current_direction = direction
        return True

    async def send_stop(self, reason: str = "stop") -> bool:
        self.current_direction = "S"
        return True

    def is_telemetry_stale(self) -> bool:
        return (time.time() - self.last_telemetry_time) > 1.0

    def set_sun_position(self, x: float, y: float, enabled: bool = True) -> None:
        self.sun_x = max(0.0, min(self.arena_width, x))
        self.sun_y = max(0.0, min(self.arena_height, y))
        self.sun_enabled = enabled

    def set_moisture(self, pct: float) -> None:
        self.sim_moisture_pct = max(0.0, min(100.0, pct))

    def _calculate_sonar_distance(self) -> float:
        """Raycast forward along rover heading to arena boundaries and obstacles."""
        rad = math.radians(self.heading)
        dx = math.cos(rad)
        dy = math.sin(rad)

        min_dist = 250.0  # Max sonar range

        # Check walls
        if dx > 0:
            d_wall = (self.arena_width - self.x) / dx
            if d_wall < min_dist:
                min_dist = d_wall
        elif dx < 0:
            d_wall = (0.0 - self.x) / dx
            if d_wall < min_dist:
                min_dist = d_wall

        if dy > 0:
            d_wall = (self.arena_height - self.y) / dy
            if d_wall < min_dist:
                min_dist = d_wall
        elif dy < 0:
            d_wall = (0.0 - self.y) / dy
            if d_wall < min_dist:
                min_dist = d_wall

        # Check circular obstacles
        for ox, oy, radius in self.obstacles:
            # Vector from rover to obstacle center
            fx = ox - self.x
            fy = oy - self.y
            # Projection onto ray
            proj = fx * dx + fy * dy
            if proj > 0:
                # Perpendicular distance
                perp_sq = (fx * fx + fy * fy) - (proj * proj)
                if perp_sq < (radius * radius):
                    d_hit = proj - math.sqrt(max(0.0, radius * radius - perp_sq))
                    if 0 < d_hit < min_dist:
                        min_dist = d_hit

        return round(max(0.0, min(250.0, min_dist)), 1)

    def _calculate_ldr_readings(self) -> tuple[int, int, float, float]:
        """Compute virtual analog LDR values based on relative angle to sun lamp."""
        if not self.sun_enabled:
            return 4000, 4000, 0.05, 0.0

        # Vector to sun
        sx = self.sun_x - self.x
        sy = self.sun_y - self.y
        dist_to_sun = math.hypot(sx, sy)
        angle_to_sun = math.degrees(math.atan2(sy, sx))

        # Relative angle to rover heading (-180 to 180)
        rel_angle = (angle_to_sun - self.heading + 180.0) % 360.0 - 180.0

        # Proximity intensity factor
        max_arena_diag = math.hypot(self.arena_width, self.arena_height)
        dist_factor = max(0.2, 1.0 - (dist_to_sun / max_arena_diag))

        # In standard polar coords: CCW is positive (+left), CW is negative (-right)
        # Left LDR is at heading +30 deg, Right LDR is at heading -30 deg
        left_angle_diff = abs(((rel_angle - (+30.0) + 180.0) % 360.0) - 180.0)
        right_angle_diff = abs(((rel_angle - (-30.0) + 180.0) % 360.0) - 180.0)

        left_intensity = max(0.05, math.cos(math.radians(min(90.0, left_angle_diff)))) * dist_factor
        right_intensity = max(0.05, math.cos(math.radians(min(90.0, right_angle_diff)))) * dist_factor

        # Invert to raw ADC (0 = brightest, 4095 = darkest)
        a1_raw = int(4095 * (1.0 - left_intensity))
        a2_raw = int(4095 * (1.0 - right_intensity))

        overall_light, ldr_err = self.calibrator.calculate_light_level_and_direction(a1_raw, a2_raw)
        return a1_raw, a2_raw, overall_light, ldr_err

    async def _simulation_loop(self) -> None:
        while self._running:
            now = time.perf_counter()
            dt = now - self._last_update_time
            self._last_update_time = now

            # Step movement physics if active and armed
            if self.is_armed and not self.is_estop and self.current_direction != "S":
                speed_ratio = self.current_speed / 255.0

                if self.current_direction == "F":
                    rad = math.radians(self.heading)
                    step = self.linear_speed_cm_s * speed_ratio * dt
                    new_x = self.x + math.cos(rad) * step
                    new_y = self.y + math.sin(rad) * step
                    # Arena boundary clamping
                    self.x = max(10.0, min(self.arena_width - 10.0, new_x))
                    self.y = max(10.0, min(self.arena_height - 10.0, new_y))

                elif self.current_direction == "B":
                    rad = math.radians(self.heading)
                    step = self.linear_speed_cm_s * speed_ratio * dt
                    new_x = self.x - math.cos(rad) * step
                    new_y = self.y - math.sin(rad) * step
                    self.x = max(10.0, min(self.arena_width - 10.0, new_x))
                    self.y = max(10.0, min(self.arena_height - 10.0, new_y))

                elif self.current_direction == "L":
                    turn_step = self.turn_speed_deg_s * speed_ratio * dt
                    self.heading = (self.heading + turn_step) % 360.0

                elif self.current_direction == "R":
                    turn_step = self.turn_speed_deg_s * speed_ratio * dt
                    self.heading = (self.heading - turn_step) % 360.0

            # Calculate simulated sensor readings
            sonar_cm = self.sonar_override if self.sonar_override is not None else self._calculate_sonar_distance()
            a1, a2, light_lvl, ldr_err = self._calculate_ldr_readings()

            # Moisture ADC (inverse: high raw = dry)
            raw_moist = int(2800 - (self.sim_moisture_pct / 100.0) * (2800 - 1400))

            self.last_telemetry_time = time.time()
            self.latest_telemetry = {
                "dist": sonar_cm,
                "moist": raw_moist,
                "moist_pct": self.sim_moisture_pct,
                "a1": a1,
                "a2": a2,
                "d1": 0 if a1 < 2000 else 1,
                "d2": 0 if a2 < 2000 else 1,
                "light_level": light_lvl,
                "light_direction_error": ldr_err,
                "ts": int(now * 1000),
                "age_seconds": 0.01,
                "pose": {
                    "x": round(self.x, 1),
                    "y": round(self.y, 1),
                    "heading": round(self.heading, 1),
                    "sun_x": round(self.sun_x, 1),
                    "sun_y": round(self.sun_y, 1),
                },
            }

            await asyncio.sleep(0.05)  # 20 Hz simulation physics loop
