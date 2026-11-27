"""Sensor calibration interface: raw AS7341 readings to CIELAB (F41).

Implementation: session S3.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from klex.color.lab import Lab
from klex.config import Settings
from klex.hal.interfaces import SensorReading


@dataclass(frozen=True)
class SensorCalibration:
    """Result of one sensor calibration. Plain data, stored as JSON (F53)."""

    method: str  # which calibrator produced it and can read ``matrix``
    dark: tuple[float, ...]  # ten raw values, LED off
    white: tuple[float, ...]  # ten raw values, LED on, white ground
    matrix: tuple[tuple[float, ...], ...]  # meaning is defined by ``method``
    n_patches: int
    residual_delta_e: float  # mean Delta E on the calibration patches

    def matrix_array(self) -> np.ndarray:
        return np.array(self.matrix, dtype=float)

    def to_dict(self) -> dict:
        return {
            "method": self.method,
            "dark": list(self.dark),
            "white": list(self.white),
            "matrix": [list(row) for row in self.matrix],
            "n_patches": self.n_patches,
            "residual_delta_e": self.residual_delta_e,
        }

    @classmethod
    def from_dict(cls, data: dict) -> SensorCalibration:
        return cls(
            method=str(data["method"]),
            dark=tuple(float(v) for v in data["dark"]),
            white=tuple(float(v) for v in data["white"]),
            matrix=tuple(tuple(float(v) for v in row) for row in data["matrix"]),
            n_patches=int(data["n_patches"]),
            residual_delta_e=float(data["residual_delta_e"]),
        )


class SensorCalibrator(Protocol):
    def calibrate(
        self,
        dark: SensorReading,
        white: SensorReading,
        patches: Sequence[tuple[SensorReading, Lab]],
    ) -> SensorCalibration:
        """Build a calibration.

        ``dark``: measurement with the LED off. ``white``: LED on, white
        ground. ``patches``: measurement and manufacturer value of each
        reference patch at the measuring position. Every reading is already
        the mean of several single readings (F40).
        """
        ...

    def normalise(self, reading: SensorReading, calibration: SensorCalibration) -> np.ndarray:
        """Ten values, 0 for dark and 1 for white: (raw - dark) / (white - dark)."""
        ...

    def to_lab(self, reading: SensorReading, calibration: SensorCalibration) -> Lab:
        """Colour of one measurement value."""
        ...


def create_sensor_calibrator(settings: Settings) -> SensorCalibrator:
    """The calibrator used in operation. S3 replaces the body."""
    from klex.color.placeholder import PlaceholderSensorCalibrator

    return PlaceholderSensorCalibrator()
