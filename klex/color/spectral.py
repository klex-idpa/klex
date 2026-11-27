"""Sensor calibration: AS7341 readings to CIELAB on the scale of the camera (F41).

A reading is first made relative: 0 for the dark value, 1 for the white
ground. The eight spectral channels then go through one 3 x 8 matrix to XYZ
and from there to CIELAB. The matrix is fitted to the reference card, the same
card the camera is calibrated with, so both instruments share one scale.

The mixing model (``absorption.py``) predicts the eight relative channel
values of a mix and uses the same matrix to turn them into a colour.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from scipy.optimize import least_squares

from klex.color.lab import (
    ILLUMINANT,
    OBSERVER,
    WHITE_XYZ,
    Lab,
    colour,
    delta_e_2000_many,
    lab_to_xyz,
    xyz_to_lab,
)
from klex.color.sensor_calibration import SensorCalibration
from klex.config import Settings
from klex.hal.interfaces import SPECTRAL_WAVELENGTHS_NM, SensorReading

METHOD = "spectral-xyz-lsq"
N_SPECTRAL = len(SPECTRAL_WAVELENGTHS_NM)

# XYZ below this is treated as black; keeps the cube root of CIELAB defined.
_MIN_XYZ = 1e-6
# A Lab error of 1 corresponds to an XYZ error of roughly 0.01, so the same
# pull towards the starting matrix needs this factor in the second stage.
_LAB_PER_XYZ = 100.0


def ideal_xyz_matrix() -> np.ndarray:
    """(3, 8) matrix of an ideal sensor: narrow bands under D65, white is white.

    Starting point of the calibration and stand-in while no calibration
    exists. A real AS7341 has wide, overlapping bands, which is exactly what
    the fit against the reference card corrects.
    """
    cmfs = colour.MSDS_CMFS[OBSERVER]
    illuminant = colour.SDS_ILLUMINANTS[ILLUMINANT]
    weights = np.array(
        [np.asarray(cmfs[w]) * float(illuminant[w]) for w in SPECTRAL_WAVELENGTHS_NM]
    ).T
    # Contiguous copy: the memory layout decides which code path the matrix
    # product takes, and with it the last bit of every colour.
    return np.ascontiguousarray(weights * (WHITE_XYZ / weights.sum(axis=1))[:, None])


def channels_to_lab(spectral: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    """Relative spectral channel values (..., 8) to CIELAB (..., 3)."""
    xyz = np.clip(np.asarray(spectral, dtype=float) @ matrix.T, _MIN_XYZ, None)
    return xyz_to_lab(xyz)


def calibration_matrix(calibration: SensorCalibration) -> np.ndarray:
    """The 3 x 8 matrix of a calibration made by this module."""
    if calibration.method != METHOD:
        raise ValueError(f"calibration was made by {calibration.method!r}, not {METHOD!r}")
    matrix = calibration.matrix_array()
    if matrix.shape != (3, N_SPECTRAL):
        raise ValueError("calibration matrix must have shape (3, 8)")
    return matrix


class SpectralSensorCalibrator:
    """Least-squares fit of the channel matrix against the reference card."""

    method = METHOD

    def __init__(self, settings: Settings | None = None) -> None:
        self.ridge = (settings or Settings()).sensor.calibration_ridge

    @staticmethod
    def _normalise(raw: np.ndarray, dark: np.ndarray, white: np.ndarray) -> np.ndarray:
        span = np.where(white - dark > 1e-9, white - dark, 1.0)
        return (raw - dark) / span

    def normalise(self, reading: SensorReading, calibration: SensorCalibration) -> np.ndarray:
        return self._normalise(
            reading.as_array(), np.array(calibration.dark), np.array(calibration.white)
        )

    def to_lab(self, reading: SensorReading, calibration: SensorCalibration) -> Lab:
        matrix = calibration_matrix(calibration)
        relative = self.normalise(reading, calibration)[:N_SPECTRAL]
        return Lab.from_array(channels_to_lab(relative, matrix))

    def calibrate(
        self,
        dark: SensorReading,
        white: SensorReading,
        patches: Sequence[tuple[SensorReading, Lab]],
    ) -> SensorCalibration:
        if len(patches) < 3:
            raise ValueError("at least three reference patches are needed")
        dark_values, white_values = dark.as_array(), white.as_array()
        if np.any(white_values[:N_SPECTRAL] <= dark_values[:N_SPECTRAL]):
            raise ValueError("white reading is not brighter than the dark reading")
        measured = np.array(
            [self._normalise(r.as_array(), dark_values, white_values) for r, _ in patches]
        )[:, :N_SPECTRAL]
        nominal = np.array([lab.as_tuple() for _, lab in patches])

        matrix = self._fit_xyz(measured, nominal)
        matrix = self._refine_lab(measured, nominal, matrix)
        residual = delta_e_2000_many(channels_to_lab(measured, matrix), nominal)
        return SensorCalibration(
            method=self.method,
            dark=tuple(float(v) for v in dark_values),
            white=tuple(float(v) for v in white_values),
            matrix=tuple(tuple(float(v) for v in row) for row in matrix),
            n_patches=len(patches),
            residual_delta_e=float(residual.mean()),
        )

    def _fit_xyz(self, measured: np.ndarray, nominal: np.ndarray) -> np.ndarray:
        """Linear least squares in XYZ, pulled towards the ideal matrix.

        The pull makes the fit defined with few patches and keeps the matrix
        from growing large entries that would amplify sensor noise.
        """
        start = ideal_xyz_matrix()
        gap = lab_to_xyz(nominal) - measured @ start.T
        normal = measured.T @ measured + self.ridge * len(measured) * np.eye(N_SPECTRAL)
        return start + np.linalg.solve(normal, measured.T @ gap).T

    def _refine_lab(
        self, measured: np.ndarray, nominal: np.ndarray, start: np.ndarray
    ) -> np.ndarray:
        """Second stage: minimise the error in CIELAB instead of XYZ.

        An XYZ fit is dominated by the bright patches. The colour difference
        is what counts, and it weighs dark patches as much as bright ones.
        """
        pull = np.sqrt(self.ridge * len(measured)) * _LAB_PER_XYZ

        def residuals(flat: np.ndarray) -> np.ndarray:
            matrix = flat.reshape(3, N_SPECTRAL)
            error = channels_to_lab(measured, matrix) - nominal
            return np.concatenate([error.ravel(), pull * (flat - start.ravel())])

        result = least_squares(residuals, start.ravel(), method="trf", max_nfev=200)
        refined = result.x.reshape(3, N_SPECTRAL)

        def mean_delta_e(matrix: np.ndarray) -> float:
            return float(delta_e_2000_many(channels_to_lab(measured, matrix), nominal).mean())

        return refined if mean_delta_e(refined) < mean_delta_e(start) else start
