"""Sensor calibration helpers for soil moisture and LDR directional tracking."""

from __future__ import annotations

import math
from typing import Any


class SensorCalibrator:
    """Handles raw ADC calibration for resistive moisture probes and differential LDR light sensing."""

    def __init__(
        self,
        moisture_dry_raw: int = 2800,
        moisture_wet_raw: int = 1400,
        swap_ldr_lr: bool = False,
    ) -> None:
        self.moisture_dry_raw = moisture_dry_raw
        self.moisture_wet_raw = moisture_wet_raw
        self.swap_ldr_lr = swap_ldr_lr

    def set_moisture_dry(self, raw_value: int) -> None:
        self.moisture_dry_raw = max(0, min(4095, raw_value))

    def set_moisture_wet(self, raw_value: int) -> None:
        self.moisture_wet_raw = max(0, min(4095, raw_value))

    def calculate_moisture_pct(self, raw_adc: int) -> float:
        """Convert raw soil moisture ADC reading into 0.0 - 100.0% moisture."""
        dry = float(self.moisture_dry_raw)
        wet = float(self.moisture_wet_raw)

        # In resistive moisture divider with pull-down, dry = higher resistance / different voltage.
        # Handle both directions (dry > wet or wet > dry)
        if abs(dry - wet) < 10:
            return 50.0

        if dry > wet:
            # Typical: Dry air = high raw reading (~2800+), Wet water = low raw reading (~1400)
            pct = ((dry - raw_adc) / (dry - wet)) * 100.0
        else:
            pct = ((raw_adc - dry) / (wet - dry)) * 100.0

        return max(0.0, min(100.0, round(pct, 1)))

    def calculate_light_level_and_direction(
        self, ldr_left_raw: int, ldr_right_raw: int
    ) -> tuple[float, float]:
        """Convert analog LDRs (0=brightest, 4095=darkest) into overall level [0..1] and direction [-1..+1]."""
        a_left = ldr_right_raw if self.swap_ldr_lr else ldr_left_raw
        a_right = ldr_left_raw if self.swap_ldr_lr else ldr_right_raw

        # LDR reading: lower ADC = more light
        # Invert so 1.0 = brightest, 0.0 = completely dark
        left_bright = max(0.0, min(1.0, 1.0 - (a_left / 4095.0)))
        right_bright = max(0.0, min(1.0, 1.0 - (a_right / 4095.0)))

        overall_level = (left_bright + right_bright) / 2.0

        # Directional error: -1.0 (fully to left), 0.0 (balanced), +1.0 (fully to right)
        total_bright = left_bright + right_bright
        if total_bright < 0.05:
            # Ambient is too dark to determine direction
            direction_error = 0.0
        else:
            direction_error = (right_bright - left_bright) / total_bright

        return round(overall_level, 3), round(direction_error, 3)
