"""Mixing model interface (F20, F24). Implementation: session S3.

The model answers one question: which colour does a mix of the five liquids
have? It is built from data points measured on the device itself (F51).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, Self

import numpy as np

from klex.color.lab import Lab, delta_e_2000_many
from klex.color.mix import Volumes, as_volumes, fractions_of
from klex.config import Settings

MODEL_FILE_NAME = "mischmodell.json"


@dataclass(frozen=True)
class DataPoint:
    """One measured mix (F51)."""

    volumes_ml: Volumes  # whole cup content at the time of the measurement
    lab: Lab  # colour the sensor measured, already converted to CIELAB
    # The same measurement as ten sensor values between 0 and 1 (dark and
    # white corrected, see SensorCalibrator.normalise). Needed by the linear
    # absorption model of F24; None for points entered without a sensor.
    channels: tuple[float, ...] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "volumes_ml", as_volumes(self.volumes_ml))

    def fractions(self) -> np.ndarray:
        return fractions_of(self.volumes_ml)


@dataclass(frozen=True)
class FitReport:
    """How well a model reproduces a set of data points, in Delta E 2000."""

    n_points: int
    mean_delta_e: float
    max_delta_e: float


class MixingModel(Protocol):
    name: str
    """Short identifier of the variant, stored with every saved model."""

    def predict(self, fractions: Sequence[float] | np.ndarray) -> Lab:
        """Colour of a mix. ``fractions``: five shares that sum to 1."""
        ...

    def predict_many(self, fractions: np.ndarray) -> np.ndarray:
        """Same for an (n, 5) array, returns an (n, 3) array of L, a, b."""
        ...

    def fit(self, points: Sequence[DataPoint]) -> FitReport:
        """Build the model from data points. Returns the fit on these points."""
        ...

    def save(self, path: Path) -> None: ...

    @classmethod
    def load(cls, path: Path) -> Self: ...


def evaluate_model(model: MixingModel, points: Sequence[DataPoint]) -> FitReport:
    """Delta E between prediction and measurement on ``points`` (T06)."""
    if not points:
        raise ValueError("no data points")
    predicted = model.predict_many(np.array([p.fractions() for p in points]))
    measured = np.array([p.lab.as_tuple() for p in points])
    delta = delta_e_2000_many(predicted, measured)
    return FitReport(len(points), float(delta.mean()), float(delta.max()))


def create_mixing_model(settings: Settings) -> MixingModel:
    """The model used in operation: the saved one, otherwise an unfitted one.

    S3 replaces the body with its own variants (F24) and their selection.
    """
    from klex.color.placeholder import PlaceholderMixingModel

    path = settings.paths.models_dir / MODEL_FILE_NAME
    if path.is_file():
        return PlaceholderMixingModel.load(path)
    return PlaceholderMixingModel()
