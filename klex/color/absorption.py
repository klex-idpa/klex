"""Mixing model, primary variant: linear absorption on the spectral channels (F20, F24).

Every liquid absorbs a part of the light in each of the eight sensor channels.
Absorbance (the negative logarithm of what gets through) adds up, so the
absorbance of a mix is a linear function of what is in the cup. The predicted
channel values go through the matrix of the sensor calibration to CIELAB.

What "what is in the cup" means is not settled before the real device is
measured, so the model has two terms and the fit decides which one is used:

``shares``  absorbance follows the share of each liquid. Water lightens.
``path``    absorbance follows the amount of each liquid in the light path
            (the sensor looks from above through the liquid onto the white
            floor). Water makes the cup deeper but not lighter.
``both``    the sum of the two.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Self

import numpy as np
from scipy.optimize import least_squares, nnls

from klex.color.lab import Lab, delta_e_2000_many, lab_to_xyz
from klex.color.model import DataPoint, FitReport, evaluate_model
from klex.color.sensor_calibration import SensorCalibration
from klex.color.spectral import (
    N_SPECTRAL,
    calibration_matrix,
    channels_to_lab,
    ideal_xyz_matrix,
)
from klex.config import N_CHANNELS, Settings

SHARES = "shares"
PATH = "path"
BOTH = "both"
BEHAVIOURS = (SHARES, PATH, BOTH)

# The path term is stated per this many ml of a liquid in the cup, which keeps
# its coefficients in the same range as those of the share term.
PATH_UNIT_ML = 100.0

# A channel below this share of white is noise. It also bounds the absorbance
# that can be read from one measurement (here 3).
_MIN_TRANSMITTANCE = 1e-3
# Cups whose total volumes differ less than this (relative spread) cannot tell
# the two behaviours apart.
_MIN_VOLUME_SPREAD = 0.05
# "both" has twice the coefficients. It is only chosen if it predicts held-out
# points clearly better than the better single term.
_BOTH_MUST_GAIN = 0.8
_FOLDS = 5
# Pull towards the starting coefficients when the fit runs on colours alone.
# Only there to pin down what the data does not determine.
_REFINE_PULL = 1.0

# Guessed absorbance of a cup filled with one liquid, channels F1 to F8. Rows:
# cyan, magenta, yellow, black, water. Used until a model has been fitted to
# data points of the device (F20); good enough to try the flows, no more.
_GUESSED_SHARES = (
    (0.05, 0.05, 0.10, 0.25, 0.60, 1.20, 1.60, 1.50),
    (0.15, 0.30, 0.80, 1.40, 1.50, 0.70, 0.10, 0.05),
    (1.40, 1.50, 0.90, 0.20, 0.05, 0.02, 0.02, 0.02),
    (2.00, 2.00, 2.00, 2.00, 2.00, 2.00, 2.00, 2.00),
    (0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00),
)


def _features(volumes: np.ndarray, behaviour: str) -> np.ndarray:
    """The inputs of the linear model: shares, amounts, or both side by side."""
    total = volumes.sum(axis=1, keepdims=True)
    shares = np.divide(volumes, total, out=np.zeros_like(volumes), where=total > 0)
    amounts = volumes / PATH_UNIT_ML
    if behaviour == SHARES:
        return shares
    if behaviour == PATH:
        return amounts
    return np.hstack([shares, amounts])


def _fit_nnls(volumes: np.ndarray, spectral: np.ndarray, behaviour: str) -> np.ndarray:
    """Non-negative least squares per channel. Returns (features, 8) coefficients.

    Negative absorbance does not exist, and forbidding it is what keeps the
    fit sensible with few data points. Rows are weighted with the measured
    transmittance: the logarithm blows up the noise of dark channels.
    """
    clipped = np.clip(spectral, _MIN_TRANSMITTANCE, None)
    absorbance = -np.log10(clipped)
    weights = np.minimum(clipped, 1.0)
    inputs = _features(volumes, behaviour)
    columns = [
        nnls(inputs * weights[:, [j]], absorbance[:, j] * weights[:, j])[0]
        for j in range(N_SPECTRAL)
    ]
    return np.column_stack(columns)


def _split_coefficients(coefficients: np.ndarray, behaviour: str) -> tuple[np.ndarray, np.ndarray]:
    zero = np.zeros((N_CHANNELS, N_SPECTRAL))
    if behaviour == SHARES:
        return coefficients, zero
    if behaviour == PATH:
        return zero, coefficients
    return coefficients[:N_CHANNELS], coefficients[N_CHANNELS:]


class AbsorptionModel:
    name = "absorption"

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        shares: Sequence[Sequence[float]] | np.ndarray = _GUESSED_SHARES,
        path: Sequence[Sequence[float]] | np.ndarray | None = None,
        to_xyz: Sequence[Sequence[float]] | np.ndarray | None = None,
        reference_ml: float | None = None,
        fitted: bool = False,
    ) -> None:
        zero = np.zeros((N_CHANNELS, N_SPECTRAL))
        self.shares = np.array(shares, dtype=float)
        self.path = zero if path is None else np.array(path, dtype=float)
        self.to_xyz = (
            ideal_xyz_matrix() if to_xyz is None else np.array(to_xyz, dtype=float, order="C")
        )
        if self.shares.shape != zero.shape or self.path.shape != zero.shape:
            raise ValueError("absorbance coefficients must have shape (5, 8)")
        if self.to_xyz.shape != (3, N_SPECTRAL):
            raise ValueError("channel matrix must have shape (3, 8)")
        # ``predict(fractions)`` has no volume. It answers for a cup of this
        # size, the first mix.
        self.reference_ml = float(
            reference_ml
            if reference_ml is not None
            else (settings or Settings()).mixing.first_mix_ml
        )
        self.fitted = fitted

    @property
    def behaviour(self) -> str:
        """Which of the two terms the model uses: shares, path or both."""
        has_shares, has_path = bool(self.shares.any()), bool(self.path.any())
        if has_path and has_shares:
            return BOTH
        return PATH if has_path else SHARES

    # Prediction -------------------------------------------------------------

    def predict_channels(self, volumes_ml: np.ndarray) -> np.ndarray:
        """Relative values of the eight spectral channels for (n, 5) cups."""
        volumes = np.atleast_2d(np.asarray(volumes_ml, dtype=float))
        absorbance = _features(volumes, SHARES) @ self.shares
        absorbance = absorbance + _features(volumes, PATH) @ self.path
        return 10.0**-absorbance

    def predict_volumes_many(self, volumes_ml: np.ndarray) -> np.ndarray:
        return channels_to_lab(self.predict_channels(volumes_ml), self.to_xyz)

    def predict_volumes(self, volumes_ml: Sequence[float] | np.ndarray) -> Lab:
        return Lab.from_array(self.predict_volumes_many(np.asarray(volumes_ml, dtype=float))[0])

    def predict_many(self, fractions: np.ndarray) -> np.ndarray:
        fractions = np.atleast_2d(np.asarray(fractions, dtype=float))
        return self.predict_volumes_many(fractions * self.reference_ml)

    def predict(self, fractions: Sequence[float] | np.ndarray) -> Lab:
        return Lab.from_array(self.predict_many(np.asarray(fractions, dtype=float))[0])

    # Fit --------------------------------------------------------------------

    def fit(
        self, points: Sequence[DataPoint], calibration: SensorCalibration | None = None
    ) -> FitReport:
        """Fit to data points.

        ``calibration`` is the sensor calibration the points were measured
        with. Without it the channel matrix is recovered from the points
        themselves, which carry channel values and colour.

        Points without channel values (rounds of finished runs, where only the
        colour is stored) cannot enter the linear fit. They are used in a
        second step that adjusts the coefficients to the measured colours.
        """
        if len(points) < N_CHANNELS:
            raise ValueError(f"at least {N_CHANNELS} data points are needed")
        spectral_points = [p for p in points if p.channels is not None]
        if calibration is not None:
            self.to_xyz = np.ascontiguousarray(calibration_matrix(calibration))
        elif spectral_points:
            self.to_xyz = self._matrix_from(spectral_points)

        if len(spectral_points) >= N_CHANNELS:
            volumes = np.array([p.volumes_ml for p in spectral_points])
            spectral = np.array([p.channels[:N_SPECTRAL] for p in spectral_points])
            measured = np.array([p.lab.as_tuple() for p in spectral_points])
            behaviour = self._choose_behaviour(volumes, spectral, measured)
            self.shares, self.path = _split_coefficients(
                _fit_nnls(volumes, spectral, behaviour), behaviour
            )
        if len(spectral_points) < len(points):
            self._refine(points)
        self.fitted = True
        return evaluate_model(self, points)

    def _matrix_from(self, points: Sequence[DataPoint]) -> np.ndarray:
        """Channel matrix that maps the channel values of the points to their colours.

        Directions the points do not cover keep the old matrix.
        """
        spectral = np.array([p.channels[:N_SPECTRAL] for p in points])
        xyz = lab_to_xyz(np.array([p.lab.as_tuple() for p in points]))
        start = self.to_xyz
        normal = spectral.T @ spectral + 1e-9 * len(points) * np.eye(N_SPECTRAL)
        gap = xyz - spectral @ start.T
        return np.ascontiguousarray(start + np.linalg.solve(normal, spectral.T @ gap).T)

    def _choose_behaviour(
        self, volumes: np.ndarray, spectral: np.ndarray, measured: np.ndarray
    ) -> str:
        """Let the data decide between shares, path and both.

        Each candidate is fitted without a part of the points and judged by
        how well it predicts the colour of exactly those.
        """
        totals = volumes.sum(axis=1)
        if len(volumes) < 2 * N_CHANNELS or np.std(totals) < _MIN_VOLUME_SPREAD * np.mean(totals):
            # All cups equally full: both behaviours describe them equally
            # well. The Pflichtenheft assumes shares (F20).
            return SHARES
        fold = np.random.default_rng(0).permutation(len(volumes)) % _FOLDS
        error = {}
        for behaviour in BEHAVIOURS:
            deltas = []
            for k in range(_FOLDS):
                held_out = fold == k
                coefficients = _fit_nnls(volumes[~held_out], spectral[~held_out], behaviour)
                absorbance = _features(volumes[held_out], behaviour) @ coefficients
                predicted = channels_to_lab(10.0**-absorbance, self.to_xyz)
                deltas.append(delta_e_2000_many(predicted, measured[held_out]))
            error[behaviour] = float(np.concatenate(deltas).mean())
        single = min((SHARES, PATH), key=lambda b: error[b])
        return BOTH if error[BOTH] < _BOTH_MUST_GAIN * error[single] else single

    def _refine(self, points: Sequence[DataPoint]) -> None:
        """Adjust the coefficients to the measured colours of all points."""
        volumes = np.array([p.volumes_ml for p in points])
        measured = np.array([p.lab.as_tuple() for p in points])
        behaviour = self.behaviour
        start = {SHARES: self.shares, PATH: self.path}.get(behaviour)
        if start is None:
            start = np.vstack([self.shares, self.path])
        inputs = _features(volumes, behaviour)

        def residuals(flat: np.ndarray) -> np.ndarray:
            absorbance = inputs @ flat.reshape(start.shape)
            error = channels_to_lab(10.0**-absorbance, self.to_xyz) - measured
            return np.concatenate([error.ravel(), _REFINE_PULL * (flat - start.ravel())])

        result = least_squares(
            residuals, start.ravel(), bounds=(0.0, np.inf), method="trf", max_nfev=60
        )
        self.shares, self.path = _split_coefficients(result.x.reshape(start.shape), behaviour)

    # Storage ----------------------------------------------------------------

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "model": self.name,
            "behaviour": self.behaviour,
            "fitted": self.fitted,
            "reference_ml": self.reference_ml,
            "path_unit_ml": PATH_UNIT_ML,
            "shares": self.shares.tolist(),
            "path": self.path.tolist(),
            "to_xyz": self.to_xyz.tolist(),
        }
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> Self:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("model") != cls.name:
            raise ValueError(f"{path} holds a different model: {data.get('model')!r}")
        return cls(
            shares=data["shares"],
            path=np.array(data["path"]) * (PATH_UNIT_ML / float(data["path_unit_ml"])),
            to_xyz=data["to_xyz"],
            reference_ml=float(data["reference_ml"]),
            fitted=bool(data["fitted"]),
        )
