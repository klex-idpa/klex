"""Image processing interface (F11, F12). Implementation: ``klex.vision.pipeline``."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np

from klex.color.lab import Lab
from klex.color.reference import ReferenceCard
from klex.config import Settings


@dataclass(frozen=True)
class CameraCalibration:
    """Result of one camera calibration. Plain data, stored as JSON (F53)."""

    method: str  # which implementation produced it and can read ``matrix``
    matrix: tuple[tuple[float, ...], ...]  # meaning is defined by ``method``
    card: str  # name of the reference card used
    n_patches: int
    residual_delta_e: float  # mean Delta E on the calibration patches

    def matrix_array(self) -> np.ndarray:
        return np.array(self.matrix, dtype=float)

    def to_dict(self) -> dict:
        return {
            "method": self.method,
            "matrix": [list(row) for row in self.matrix],
            "card": self.card,
            "n_patches": self.n_patches,
            "residual_delta_e": self.residual_delta_e,
        }

    @classmethod
    def from_dict(cls, data: dict) -> CameraCalibration:
        return cls(
            method=str(data["method"]),
            matrix=tuple(tuple(float(v) for v in row) for row in data["matrix"]),
            card=str(data["card"]),
            n_patches=int(data["n_patches"]),
            residual_delta_e=float(data["residual_delta_e"]),
        )


@dataclass(frozen=True)
class DominantColour:
    lab: Lab
    share: float  # part of the evaluated pixels, 0 to 1


class Vision(Protocol):
    def calibrate(self, frame: np.ndarray, card: ReferenceCard) -> CameraCalibration:
        """Correction matrix from a frame of the reference card (F11).

        ``frame``: uint8, shape (height, width, 3), RGB, as ``Camera.capture``
        returns it. Raises ``ValueError`` if the card cannot be evaluated.
        """
        ...

    def to_lab(self, pixels: np.ndarray, calibration: CameraCalibration) -> np.ndarray:
        """Camera RGB (uint8, shape (..., 3)) to CIELAB, same leading shape."""
        ...

    def dominant_colours(
        self, frame: np.ndarray, calibration: CameraCalibration
    ) -> list[DominantColour]:
        """The dominant colours of the object in the frame (F12).

        Three to five colours (``Settings.vision``), largest share first. Fewer
        are returned if the object does not hold that many distinct colours,
        none if the box is empty. Shares are relative to the object.
        """
        ...


def create_vision(settings: Settings) -> Vision:
    """The image processing used in operation."""
    from klex.vision.pipeline import KlexVision

    return KlexVision(settings)
