"""Deliberately simple stand-ins for the work of session S3.

They are good enough to run complete flows against the simulator, so that the
control layer (S4) can be built before the real model and optimizer exist.
They are not meant to meet the accuracy goals of the Pflichtenheft.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Self

import numpy as np
from scipy.optimize import nnls

from klex.color.lab import (
    Lab,
    delta_e_2000_many,
    lab_to_linear_srgb,
    lab_to_xyz,
    linear_srgb_to_lab,
    xyz_to_lab,
)
from klex.color.mix import as_volumes, fractions_of
from klex.color.model import DataPoint, FitReport, MixingModel, evaluate_model
from klex.color.optimizer import Correction, Recipe
from klex.color.sensor_calibration import SensorCalibration
from klex.config import N_CHANNELS, Settings
from klex.hal.interfaces import SPECTRAL_WAVELENGTHS_NM, SensorReading

# Guessed absorbance of each liquid in the red, green and blue band. Rows:
# cyan, magenta, yellow, black, water. Replaced by fit().
_GUESSED_ABSORBANCE = (
    (1.50, 0.30, 0.10),
    (0.30, 1.50, 0.50),
    (0.03, 0.15, 1.40),
    (2.00, 2.00, 2.00),
    (0.00, 0.00, 0.00),
)


class PlaceholderMixingModel:
    """Beer-Lambert in three bands: absorbance in linear RGB adds up."""

    name = "placeholder-rgb-absorbance"

    def __init__(self, absorbance: Sequence[Sequence[float]] = _GUESSED_ABSORBANCE) -> None:
        self.absorbance = np.array(absorbance, dtype=float)
        if self.absorbance.shape != (N_CHANNELS, 3):
            raise ValueError("absorbance must have shape (5, 3)")

    def predict_many(self, fractions: np.ndarray) -> np.ndarray:
        fractions = np.atleast_2d(np.asarray(fractions, dtype=float))
        return linear_srgb_to_lab(10.0 ** -(fractions @ self.absorbance))

    def predict(self, fractions: Sequence[float] | np.ndarray) -> Lab:
        return Lab.from_array(self.predict_many(np.asarray(fractions, dtype=float))[0])

    def fit(self, points: Sequence[DataPoint]) -> FitReport:
        if len(points) < N_CHANNELS:
            raise ValueError(f"at least {N_CHANNELS} data points are needed")
        fractions = np.array([p.fractions() for p in points])
        rgb = lab_to_linear_srgb(np.array([p.lab.as_tuple() for p in points]))
        measured = -np.log10(np.clip(rgb, 1e-3, 1.0))
        self.absorbance = np.column_stack([nnls(fractions, measured[:, i])[0] for i in range(3)])
        return evaluate_model(self, points)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {"model": self.name, "absorbance": self.absorbance.tolist()}
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> Self:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("model") != cls.name:
            raise ValueError(f"{path} holds a different model: {data.get('model')!r}")
        return cls(data["absorbance"])


class PlaceholderOptimizer:
    """Random search over candidate mixes instead of a numerical optimizer."""

    def __init__(
        self, model: MixingModel, settings: Settings, n_candidates: int = 4000, seed: int = 0
    ) -> None:
        self.model = model
        self.settings = settings
        self.n_candidates = n_candidates
        self.seed = seed

    def _shares(self, rng: np.random.Generator, n: int) -> np.ndarray:
        """Random points on the simplex, half of them with few liquids."""
        sparse = rng.dirichlet(np.full(N_CHANNELS, 0.3), n // 2)
        even = rng.dirichlet(np.ones(N_CHANNELS), n - n // 2)
        return np.vstack([np.eye(N_CHANNELS), sparse, even])

    def _drop_small(self, volumes: np.ndarray, keep_total: bool) -> np.ndarray:
        """Amounts the pumps cannot dose are removed."""
        total = volumes.sum()
        volumes = np.where(volumes < self.settings.mixing.min_dose_ml, 0.0, volumes)
        if keep_total and volumes.sum() > 0:
            volumes = volumes * total / volumes.sum()
        return volumes

    def first_recipe(self, target: Lab) -> Recipe:
        mixing = self.settings.mixing
        aimed = target.lighter(mixing.lightness_offset)
        rng = np.random.default_rng(self.seed)
        shares = self._shares(rng, self.n_candidates)
        best = shares[0]
        spread = 0.0
        # Search wide first, then twice more around the best candidate.
        for _ in range(3):
            if spread:
                shares = np.abs(best + rng.normal(0.0, spread, (self.n_candidates, N_CHANNELS)))
                shares = np.vstack([best, shares / shares.sum(axis=1, keepdims=True)])
            delta = delta_e_2000_many(self.model.predict_many(shares), aimed.as_array())
            best = shares[int(np.argmin(delta))]
            spread = 0.05 if not spread else spread / 4

        volumes = self._drop_small(best * mixing.first_mix_ml, keep_total=True)
        predicted = self.model.predict(fractions_of(volumes))
        expected = predicted.delta_e(aimed)
        return Recipe(
            target=target,
            aimed_at=aimed,
            volumes_ml=as_volumes(volumes),
            predicted=predicted,
            expected_delta_e=expected,
            delta_e_to_target=predicted.delta_e(target),
            reachable=expected <= mixing.unreachable_delta_e,
        )

    def correction(
        self, target: Lab, cup_ml: Sequence[float], measured: Lab | None = None
    ) -> Correction:
        mixing = self.settings.mixing
        cup = np.array(as_volumes(cup_ml))
        modelled = self.model.predict(fractions_of(cup))
        current = measured or modelled
        # The model is assumed to be off by the same amount after the addition.
        offset = current.as_array() - modelled.as_array()
        current_delta_e = current.delta_e(target)
        nothing = Correction(
            additions_ml=as_volumes(np.zeros(N_CHANNELS)),
            predicted=current,
            expected_delta_e=current_delta_e,
            current_delta_e=current_delta_e,
            improves=False,
        )
        room = mixing.max_volume_ml - cup.sum()
        if room < mixing.min_dose_ml:
            return nothing

        rng = np.random.default_rng(self.seed)
        shares = self._shares(rng, self.n_candidates)
        # Small additions are tried far more often than large ones.
        sizes = room * rng.uniform(0.0, 1.0, (len(shares), 1)) ** 2
        additions = np.array([self._drop_small(a, keep_total=False) for a in shares * sizes])
        after = cup + additions
        predicted = self.model.predict_many(after / after.sum(axis=1, keepdims=True)) + offset
        delta = delta_e_2000_many(predicted, target.as_array())
        index = int(np.argmin(delta))
        if additions[index].sum() <= 0:
            return nothing
        if delta[index] > current_delta_e - mixing.min_improvement_delta_e:
            return nothing
        return Correction(
            additions_ml=as_volumes(additions[index]),
            predicted=Lab.from_array(predicted[index]),
            expected_delta_e=float(delta[index]),
            current_delta_e=current_delta_e,
            improves=True,
        )


class PlaceholderSensorCalibrator:
    """One matrix from the eight spectral channels to XYZ, then to CIELAB."""

    method = "placeholder-spectral-xyz"
    _n_spectral = len(SPECTRAL_WAVELENGTHS_NM)

    def _normalise(self, raw: np.ndarray, dark: np.ndarray, white: np.ndarray) -> np.ndarray:
        span = np.where(white - dark > 1e-9, white - dark, 1.0)
        return (raw - dark) / span

    def normalise(self, reading: SensorReading, calibration: SensorCalibration) -> np.ndarray:
        return self._normalise(
            reading.as_array(), np.array(calibration.dark), np.array(calibration.white)
        )

    def _lab(self, normalised: np.ndarray, matrix: np.ndarray) -> np.ndarray:
        xyz = np.clip(normalised[..., : self._n_spectral] @ matrix.T, 1e-6, None)
        return xyz_to_lab(xyz)

    def to_lab(self, reading: SensorReading, calibration: SensorCalibration) -> Lab:
        self._check(calibration)
        return Lab.from_array(
            self._lab(self.normalise(reading, calibration), calibration.matrix_array())
        )

    def calibrate(
        self,
        dark: SensorReading,
        white: SensorReading,
        patches: Sequence[tuple[SensorReading, Lab]],
    ) -> SensorCalibration:
        if len(patches) < 3:
            raise ValueError("at least three reference patches are needed")
        dark_values, white_values = dark.as_array(), white.as_array()
        if np.any(white_values[: self._n_spectral] <= dark_values[: self._n_spectral]):
            raise ValueError("white reading is not brighter than the dark reading")
        measured = np.array(
            [self._normalise(r.as_array(), dark_values, white_values) for r, _ in patches]
        )
        nominal = np.array([lab.as_tuple() for _, lab in patches])
        solution, *_ = np.linalg.lstsq(
            measured[:, : self._n_spectral], lab_to_xyz(nominal), rcond=1e-6
        )
        matrix = solution.T
        residual = delta_e_2000_many(self._lab(measured, matrix), nominal)
        return SensorCalibration(
            method=self.method,
            dark=tuple(float(v) for v in dark_values),
            white=tuple(float(v) for v in white_values),
            matrix=tuple(tuple(float(v) for v in row) for row in matrix),
            n_patches=len(patches),
            residual_delta_e=float(residual.mean()),
        )

    def _check(self, calibration: SensorCalibration) -> None:
        if calibration.method != self.method:
            raise ValueError(f"calibration was made by {calibration.method!r}")
