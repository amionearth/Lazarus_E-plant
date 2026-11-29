"""Unit tests for ESP32 Rover client, SimRover, and safety supervisor."""

import asyncio
import pytest

from sprout.rover.sim_rover import SimRover
from sprout.rover.calibration import SensorCalibrator


def test_sim_rover_safety_and_arm():
    async def _test():
        rover = SimRover(arena_width=200, arena_height=200)
        await rover.start()

        # 1. Motors must start DISARMED
        assert rover.is_armed is False
        assert rover.is_estop is False

        # 2. Movement rejected while DISARMED
        moved = await rover.move("F")
        assert moved is False
        assert rover.current_direction == "S"

        # 3. ARM motors
        rover.arm()
        assert rover.is_armed is True

        moved = await rover.move("F")
        assert moved is True
        assert rover.current_direction == "F"

        # 4. Emergency Stop
        rover.emergency_stop()
        assert rover.is_estop is True
        assert rover.is_armed is False
        assert rover.current_direction == "S"

        # Cannot move while E-STOP is active
        moved_after_estop = await rover.move("F")
        assert moved_after_estop is False

        # Reset E-STOP
        rover.reset_estop()
        assert rover.is_estop is False
        assert rover.is_armed is False  # Must remain disarmed until explicitly armed

        await rover.stop()

    asyncio.run(_test())


def test_sim_rover_telemetry_schema_has_no_pir():
    async def _test():
        rover = SimRover(arena_width=200, arena_height=200)
        await rover.start()
        await asyncio.sleep(0.08)

        telem = rover.latest_telemetry
        # Verify required keys
        assert "dist" in telem
        assert "moist" in telem
        assert "a1" in telem
        assert "a2" in telem
        assert "d1" in telem
        assert "d2" in telem
        assert "ts" in telem

        # STRICT RULE 7: NO PIR SENSOR IN TELEMETRY!
        assert "pir" not in telem, "PIR field must NOT exist in SPROUT telemetry!"

        await rover.stop()

    asyncio.run(_test())


def test_sun_lamp_affects_ldr_readings():
    async def _test():
        rover = SimRover(arena_width=300, arena_height=300)
        rover.x = 150.0
        rover.y = 150.0
        rover.heading = 90.0  # Facing up (+Y)
        await rover.start()

        # Place sun lamp to the right of rover
        rover.set_sun_position(x=250.0, y=150.0, enabled=True)
        await asyncio.sleep(0.08)

        # Right LDR (a2) should see more light -> lower ADC reading than Left LDR (a1)
        telem_right = rover.latest_telemetry
        assert telem_right["light_direction_error"] > 0.0

        # Place sun lamp to the left of rover
        rover.set_sun_position(x=50.0, y=150.0, enabled=True)
        await asyncio.sleep(0.08)

        telem_left = rover.latest_telemetry
        assert telem_left["light_direction_error"] < 0.0

        await rover.stop()

    asyncio.run(_test())


def test_sensor_calibrator():
    cal = SensorCalibrator(moisture_dry_raw=2800, moisture_wet_raw=1400)

    # Dry test
    assert cal.calculate_moisture_pct(2800) == 0.0
    # Wet test
    assert cal.calculate_moisture_pct(1400) == 100.0
    # Midpoint
    assert 45.0 <= cal.calculate_moisture_pct(2100) <= 55.0

    # LDR directional test
    level, err = cal.calculate_light_level_and_direction(ldr_left_raw=1000, ldr_right_raw=3000)
    # Left is brighter (lower raw) -> negative direction error (pointing left)
    assert err < 0.0
