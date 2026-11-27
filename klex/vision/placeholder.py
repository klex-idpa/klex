"""Deliberately simple stand-in for the work of session S2.

It expects the reference card to fill the whole frame, as the simulated camera
renders it, and it does not separate the object from the floor of the box.
"""

from __future__ import annotations

import cv2
import numpy as np

from klex.color.lab import Lab, delta_e_2000_many, lab_to_xyz, xyz_to_lab
from klex.color.reference import ReferenceCard
from klex.config import Settings
from klex.vision.api import CameraCalibration, DominantColour

# Assumed transfer curve of the camera. The matrix absorbs what is left.
_GAMMA = 2.2
_MAX_PIXELS = 20000
_MERGE_DISTANCE = 6.0  # clusters closer than this in CIELAB are one colour


class PlaceholderVision:
    method = "placeholder-linear-xyz"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _linear(self, pixels: np.ndarray) -> np.ndarray:
        return (np.asarray(pixels, dtype=float) / 255.0) ** _GAMMA

    def _lab(self, pixels: np.ndarray, matrix: np.ndarray) -> np.ndarray:
        return xyz_to_lab(np.clip(self._linear(pixels) @ matrix.T, 1e-6, None))

    def calibrate(self, frame: np.ndarray, card: ReferenceCard) -> CameraCalibration:
        _check_frame(frame)
        height, width = frame.shape[:2]
        means = []
        for index in range(len(card.patches)):
            x0, y0, x1, y1 = card.cell_box(index, width, height)
            means.append(frame[y0:y1, x0:x1].reshape(-1, 3).mean(axis=0))
        means = np.array(means)
        nominal = card.labs()
        solution, *_ = np.linalg.lstsq(self._linear(means), lab_to_xyz(nominal), rcond=None)
        matrix = solution.T
        residual = delta_e_2000_many(self._lab(means, matrix), nominal)
        return CameraCalibration(
            method=self.method,
            matrix=tuple(tuple(float(v) for v in row) for row in matrix),
            card=card.name,
            n_patches=len(card.patches),
            residual_delta_e=float(residual.mean()),
        )

    def to_lab(self, pixels: np.ndarray, calibration: CameraCalibration) -> np.ndarray:
        if calibration.method != self.method:
            raise ValueError(f"calibration was made by {calibration.method!r}")
        return self._lab(pixels, calibration.matrix_array())

    def dominant_colours(
        self, frame: np.ndarray, calibration: CameraCalibration
    ) -> list[DominantColour]:
        _check_frame(frame)
        vision = self.settings.vision
        pixels = frame.reshape(-1, 3)
        step = max(1, len(pixels) // _MAX_PIXELS)
        lab = self.to_lab(pixels[::step], calibration).astype(np.float32)

        cv2.setRNGSeed(0)
        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.2)
        _, labels, centres = cv2.kmeans(
            lab, vision.max_colours, None, criteria, 3, cv2.KMEANS_PP_CENTERS
        )
        counts = np.bincount(labels.ravel(), minlength=vision.max_colours).astype(float)

        # k-means splits a flat colour when asked for more clusters than there
        # are colours, so near-identical clusters are joined again.
        merged: list[tuple[np.ndarray, float]] = []
        for index in np.argsort(-counts):
            if counts[index] == 0:
                continue
            for i, (centre, count) in enumerate(merged):
                if np.linalg.norm(centre - centres[index]) < _MERGE_DISTANCE:
                    total = count + counts[index]
                    merged[i] = ((centre * count + centres[index] * counts[index]) / total, total)
                    break
            else:
                merged.append((centres[index].astype(float), counts[index]))

        total = sum(count for _, count in merged)
        colours = [DominantColour(Lab.from_array(c), float(n / total)) for c, n in merged]
        colours.sort(key=lambda colour: -colour.share)
        kept = [c for c in colours if c.share >= vision.min_share]
        return (kept or colours[:1])[: vision.max_colours]


def _check_frame(frame: np.ndarray) -> None:
    if frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype != np.uint8:
        raise ValueError("expected a uint8 RGB frame of shape (height, width, 3)")
