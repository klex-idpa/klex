"""The image processing used in operation: calibration and dominant colours."""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np

from klex.color.lab import Lab
from klex.color.reference import ReferenceCard
from klex.config import Settings
from klex.vision import calibration as fitting
from klex.vision import dominant
from klex.vision.api import CameraCalibration, DominantColour


class KlexVision:
    """Implements ``klex.vision.Vision`` and adds the reports around it."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def calibrate(self, frame: np.ndarray, card: ReferenceCard) -> CameraCalibration:
        # The held-out residuals cost several more fits and are not part of
        # the stored result, so the plain calibration skips them.
        return fitting.calibrate(frame, card, self.settings.vision, holdout=False).calibration

    def calibration_report(self, frame: np.ndarray, card: ReferenceCard):
        """The same calibration with the residual of every patch (F11)."""
        return fitting.calibrate(frame, card, self.settings.vision)

    def compare_forms(self, frame: np.ndarray, card: ReferenceCard):
        return fitting.compare_forms(frame, card, self.settings.vision)

    def start_patch_calibration(self, reference: str) -> fitting.PatchCalibrator:
        """Open a calibration from single patches, one frame each (F11).

        ``reference`` names the source of the colours, a colour fan for
        example. Then ``set_flat``, ``add_patch`` and ``finish`` on the result.
        """
        return fitting.PatchCalibrator(self.settings.vision, reference)

    def calibrate_patches(
        self,
        captures: Iterable[fitting.PatchCapture],
        reference: str,
        flat: np.ndarray | None = None,
    ) -> CameraCalibration:
        """The same from a finished list of captures, without the report."""
        return fitting.calibrate_patches(
            captures, self.settings.vision, reference, flat, holdout=False
        ).calibration

    def patch_colour(self, frame: np.ndarray, calibration: CameraCalibration) -> Lab:
        """CIELAB of a single patch lying at ``vision.patch_region``."""
        sample = fitting.sample_patch(frame, self.settings.vision)
        correction = fitting.Correction.from_calibration(calibration)
        return Lab.from_array(correction.to_lab(np.array(sample.rgb), sample.u2, sample.v2))

    def to_lab(self, pixels: np.ndarray, calibration: CameraCalibration) -> np.ndarray:
        """Camera RGB to CIELAB for pixels without a known place in the frame.

        The loss of light towards the frame edges depends on the position, so
        it is not removed here. ``frame_to_lab`` does that for whole frames.
        """
        pixels = np.asarray(pixels)
        if pixels.dtype != np.uint8 or pixels.shape[-1] != 3:
            raise ValueError("expected uint8 RGB pixels of shape (..., 3)")
        return fitting.Correction.from_calibration(calibration).to_lab(pixels)

    def frame_to_lab(self, frame: np.ndarray, calibration: CameraCalibration) -> np.ndarray:
        return dominant.frame_to_lab(frame, fitting.Correction.from_calibration(calibration))

    def patch_colours(
        self, frame: np.ndarray, card: ReferenceCard, calibration: CameraCalibration
    ) -> np.ndarray:
        """CIELAB of every patch of the card in a frame, shape (patches, 3)."""
        correction = fitting.Correction.from_calibration(calibration)
        samples = fitting.sample_patches(frame, card, self.settings.vision)
        return correction.to_lab(
            np.array([s.rgb for s in samples]),
            np.array([s.u2 for s in samples]),
            np.array([s.v2 for s in samples]),
        )

    def dominant_colours(
        self, frame: np.ndarray, calibration: CameraCalibration
    ) -> list[DominantColour]:
        correction = fitting.Correction.from_calibration(calibration)
        return dominant.dominant_colours(frame, correction, self.settings.vision)
