"""ESP32 Rover Client: High-level hardware abstraction layer with motor safety watchdog and telemetry polling."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Optional

import httpx

from sprout.rover.calibration import SensorCalibrator

logger = logging.getLogger("sprout.rover")


class EspRoverClient:
    """Client for ESP32 4WD Rover HTTP API with fail-safe telemetry and motor supervision."""

    def __init__(
        self,
        base_url: str = "http://sprout-rover.local",
        poll_rate_hz: float = 8.0,
        refresh_rate_hz: float = 5.0,
        timeout_seconds: float = 1.0,
        calibrator: Optional[SensorCalibrator] = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.poll_rate_hz = poll_rate_hz
        self.refresh_rate_hz = refresh_rate_hz
        self.timeout_seconds = timeout_seconds
        self.calibrator = calibrator or SensorCalibrator()

        self._client: Optional[httpx.AsyncClient] = None
        self._poll_task: Optional[asyncio.Task] = None
        self._refresh_task: Optional[asyncio.Task] = None
        self._running = False
        self._lock = asyncio.Lock()

        # Safety & State
        self.is_armed = False
        self.is_estop = False
        self.connected = False
        self.current_direction = "S"
        self.current_speed = 200

        # Latest Telemetry
        self.latest_telemetry: dict[str, Any] = {
            "dist": -1.0,
            "moist": 0,
            "moist_pct": 0.0,
            "a1": 0,
            "a2": 0,
            "d1": 0,
            "d2": 0,
            "light_level": 0.0,
            "light_direction_error": 0.0,
            "ts": 0,
            "age_seconds": 999.0,
        }
        self.last_telemetry_time = 0.0
        self.info_data: dict[str, Any] = {}

    async def start(self) -> None:
        """Start polling sensors and background safety watchdog."""
        if self._running:
            return
        self._running = True
        self._client = httpx.AsyncClient(timeout=self.timeout_seconds)
        self._poll_task = asyncio.create_task(self._poll_loop())
        self._refresh_task = asyncio.create_task(self._refresh_loop())
        logger.info("EspRoverClient started for %s (Motors initially DISARMED)", self.base_url)

    async def stop(self) -> None:
        """Halt all movement and disconnect."""
        self._running = False
        self.is_armed = False
        await self.send_stop(reason="client_stop")

        if self._poll_task:
            self._poll_task.cancel()
            self._poll_task = None
        if self._refresh_task:
            self._refresh_task.cancel()
            self._refresh_task = None
        if self._client:
            await self._client.aclose()
            self._client = None
        logger.info("EspRoverClient stopped.")

    def arm(self) -> None:
        if self.is_estop:
            logger.warning("Cannot ARM rover while E-STOP is engaged!")
            return
        self.is_armed = True
        logger.info("ROVER MOTORS ARMED.")

    def disarm(self) -> None:
        self.is_armed = False
        asyncio.create_task(self.send_stop(reason="disarm"))
        logger.info("ROVER MOTORS DISARMED.")

    def emergency_stop(self) -> None:
        self.is_estop = True
        self.is_armed = False
        self.current_direction = "S"
        asyncio.create_task(self.send_stop(reason="emergency_stop"))
        logger.warning("EMERGENCY STOP ACTIVATED! All motors cut.")

    def reset_estop(self) -> None:
        self.is_estop = False
        self.is_armed = False
        logger.info("E-STOP cleared. Motors remain disarmed until explicitly armed.")

    async def set_speed(self, speed: int) -> bool:
        """Set motor speed (0-255)."""
        self.current_speed = max(0, min(255, speed))
        if not self._client or not self.connected:
            return False
        try:
            resp = await self._client.get(f"{self.base_url}/speed?val={self.current_speed}")
            return resp.status_code == 200
        except Exception as exc:
            logger.warning("Error setting speed on rover: %s", exc)
            return False

    async def move(self, direction: str) -> bool:
        """Command rover movement: F (forward), B (backward), L (left), R (right), S (stop)."""
        direction = direction.upper()
        if direction not in ("F", "B", "L", "R", "S"):
            logger.error("Invalid move direction %r", direction)
            return False

        if direction != "S":
            # Safety guards
            if self.is_estop:
                logger.warning("Movement rejected: E-STOP is active.")
                return False
            if not self.is_armed:
                logger.warning("Movement rejected: Motors are DISARMED.")
                return False
            if self.is_telemetry_stale():
                logger.warning("Movement rejected: Telemetry is STALE (>1.0s).")
                await self.send_stop(reason="stale_telemetry")
                return False
            if direction == "F" and self.latest_telemetry["dist"] != -1 and self.latest_telemetry["dist"] < 20.0:
                logger.warning("Forward movement rejected: Obstacle detected within 20cm (dist=%.1fcm).", self.latest_telemetry["dist"])
                return False

        self.current_direction = direction
        return await self._send_move_raw(direction)

    async def send_stop(self, reason: str = "stop") -> bool:
        self.current_direction = "S"
        return await self._send_move_raw("S")

    async def _send_move_raw(self, direction: str) -> bool:
        if not self._client:
            return False
        try:
            resp = await self._client.get(f"{self.base_url}/move?dir={direction}")
            return resp.status_code == 200
        except Exception as exc:
            logger.warning("Error issuing /move to %s: %s", self.base_url, exc)
            return False

    def is_telemetry_stale(self) -> bool:
        if self.last_telemetry_time == 0.0:
            return True
        return (time.time() - self.last_telemetry_time) > 1.0

    async def fetch_info(self) -> dict[str, Any]:
        if not self._client:
            return {}
        try:
            resp = await self._client.get(f"{self.base_url}/info")
            if resp.status_code == 200:
                self.info_data = resp.json()
                return self.info_data
        except Exception:
            pass
        return {}

    async def _poll_loop(self) -> None:
        interval = 1.0 / max(1.0, self.poll_rate_hz)
        while self._running:
            if self._client:
                try:
                    t0 = time.time()
                    resp = await self._client.get(f"{self.base_url}/sensors")
                    if resp.status_code == 200:
                        raw = resp.json()
                        self.last_telemetry_time = time.time()
                        self.connected = True

                        moist_raw = int(raw.get("moist", 0))
                        a1 = int(raw.get("a1", 0))
                        a2 = int(raw.get("a2", 0))

                        moist_pct = self.calibrator.calculate_moisture_pct(moist_raw)
                        light_level, ldr_err = self.calibrator.calculate_light_level_and_direction(a1, a2)

                        self.latest_telemetry = {
                            "dist": float(raw.get("dist", -1.0)),
                            "moist": moist_raw,
                            "moist_pct": moist_pct,
                            "a1": a1,
                            "a2": a2,
                            "d1": int(raw.get("d1", 0)),
                            "d2": int(raw.get("d2", 0)),
                            "light_level": light_level,
                            "light_direction_error": ldr_err,
                            "ts": raw.get("ts", 0),
                            "age_seconds": round(time.time() - self.last_telemetry_time, 2),
                        }
                    else:
                        self.connected = False
                except Exception:
                    self.connected = False

            # Failsafe: if telemetry is stale while moving, stop immediately
            if self.current_direction != "S" and self.is_telemetry_stale():
                logger.warning("Watchdog trigger: Stale telemetry during motion. Halting.")
                await self.send_stop(reason="stale_telemetry_watchdog")

            await asyncio.sleep(interval)

    async def _refresh_loop(self) -> None:
        """Periodically refreshes active movement command at ~5 Hz to keep ESP32 watchdog happy."""
        interval = 1.0 / max(1.0, self.refresh_rate_hz)
        while self._running:
            if self.current_direction != "S" and self.is_armed and not self.is_estop and not self.is_telemetry_stale():
                await self._send_move_raw(self.current_direction)
            await asyncio.sleep(interval)
