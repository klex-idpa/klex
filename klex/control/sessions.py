"""Working data of the guided flows that span several commands."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from klex.color.mix import Volumes
from klex.color.optimizer import Recipe
from klex.color.reference import Patch
from klex.control.status import SelftestResult
from klex.hal.interfaces import SensorReading
from klex.vision.api import CameraCalibration


@dataclass
class DataCaptureSession:
    base: str  # the series of each cup is derived from it
    rng: np.random.Generator
    # Additions per cup from collection_plan. None: random additions.
    plan: list[list[Volumes]] | None = None
    plan_seed: int = 0
    step: int = 0  # planned additions already made into the current cup
    cup_number: int = 1
    points_in_cup: int = 0
    points_total: int = 0

    @property
    def series(self) -> str:
        return f"{self.base}-b{self.cup_number}"


@dataclass
class SelftestSession:
    series: str
    targets: list[tuple[Patch, Recipe]]
    index: int = 0
    results: list[SelftestResult] = field(default_factory=list)


@dataclass
class PumpCalibrationSession:
    channel: int
    runs: list[tuple[float, float]] = field(default_factory=list)
    pending_s: float | None = None
    flow: float | None = None
    afterflow: float = 0.0


@dataclass
class CameraCalibrationSession:
    result: CameraCalibration | None = None


@dataclass
class PatchCalibrationSession:
    calibrator: Any  # klex.vision PatchCalibrator
    flat: str = "pending"  # "pending", "done" or "skipped"
    report: Any = None  # CalibrationReport of the last finish, None once patches changed
    saved: bool = False


@dataclass
class SensorCalibrationSession:
    dark: SensorReading | None = None
    white: SensorReading | None = None
    patches: dict[int, SensorReading] = field(default_factory=dict)


Session = (
    DataCaptureSession
    | SelftestSession
    | PumpCalibrationSession
    | CameraCalibrationSession
    | PatchCalibrationSession
    | SensorCalibrationSession
)
