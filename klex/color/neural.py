"""Mixing model, second variant: a small neural net (F24).

One hidden layer from the cup content straight to the three CIELAB values. It
knows nothing about light or absorption and has to learn everything from the
data points, which is the point of comparing it with the absorption model.

scikit-learn only trains the net. The weights are stored as plain numbers and
the prediction is a few matrix products, so a saved model is a readable JSON
file and does not depend on the scikit-learn version it was trained with.
"""

from __future__ import annotations

import json
import warnings
from collections.abc import Sequence
from pathlib import Path
from typing import Self

import numpy as np

from klex.color.lab import Lab
from klex.color.model import DataPoint, FitReport, evaluate_model
from klex.config import N_CHANNELS, Settings

# Amounts are fed in per this many ml, so that they are of the same size as
# the shares.
_AMOUNT_UNIT_ML = 100.0
# Several nets from different random starts are averaged: with so few data
# points a single small net depends too much on where its training started.
_ENSEMBLE = 5


def _inputs(volumes: np.ndarray) -> np.ndarray:
    """Shares and amounts side by side, so the net can use either.

    The colour may follow the shares or the amount of dye in the light path.
    """
    total = volumes.sum(axis=1, keepdims=True)
    shares = np.divide(volumes, total, out=np.zeros_like(volumes), where=total > 0)
    return np.hstack([shares, volumes / _AMOUNT_UNIT_ML])


class NeuralModel:
    name = "neural-net"

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        reference_ml: float | None = None,
        seed: int = 0,
    ) -> None:
        settings = settings or Settings()
        self.hidden_units = settings.model.mlp_hidden_units
        self.alpha = settings.model.mlp_alpha
        self.reference_ml = float(
            reference_ml if reference_ml is not None else settings.mixing.first_mix_ml
        )
        self.seed = seed
        # One entry per net: (hidden weights, hidden offsets, output weights,
        # output offsets). Empty until fit() or load().
        self.nets: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []
        self.input_mean = np.zeros(2 * N_CHANNELS)
        self.input_scale = np.ones(2 * N_CHANNELS)
        self.output_mean = np.zeros(3)
        self.output_scale = np.ones(3)

    @property
    def fitted(self) -> bool:
        return bool(self.nets)

    # Prediction -------------------------------------------------------------

    def predict_volumes_many(self, volumes_ml: np.ndarray) -> np.ndarray:
        if not self.nets:
            raise ValueError("the neural model has not been fitted")
        volumes = np.atleast_2d(np.asarray(volumes_ml, dtype=float))
        scaled = (_inputs(volumes) - self.input_mean) / self.input_scale
        outputs = [
            np.tanh(scaled @ hidden + hidden_offset) @ out + out_offset
            for hidden, hidden_offset, out, out_offset in self.nets
        ]
        lab = np.mean(outputs, axis=0) * self.output_scale + self.output_mean
        # Lightness outside 0 to 100 does not exist; the net may extrapolate.
        lab[:, 0] = np.clip(lab[:, 0], 0.0, 100.0)
        return lab

    def predict_volumes(self, volumes_ml: Sequence[float] | np.ndarray) -> Lab:
        return Lab.from_array(self.predict_volumes_many(np.asarray(volumes_ml, dtype=float))[0])

    def predict_many(self, fractions: np.ndarray) -> np.ndarray:
        fractions = np.atleast_2d(np.asarray(fractions, dtype=float))
        return self.predict_volumes_many(fractions * self.reference_ml)

    def predict(self, fractions: Sequence[float] | np.ndarray) -> Lab:
        return Lab.from_array(self.predict_many(np.asarray(fractions, dtype=float))[0])

    # Fit --------------------------------------------------------------------

    def fit(self, points: Sequence[DataPoint]) -> FitReport:
        # Imported here: scikit-learn is slow to load and only training needs it.
        from sklearn.exceptions import ConvergenceWarning
        from sklearn.neural_network import MLPRegressor

        if len(points) < N_CHANNELS:
            raise ValueError(f"at least {N_CHANNELS} data points are needed")
        inputs = _inputs(np.array([p.volumes_ml for p in points]))
        outputs = np.array([p.lab.as_tuple() for p in points])
        self.input_mean = inputs.mean(axis=0)
        self.input_scale = np.where(inputs.std(axis=0) > 1e-9, inputs.std(axis=0), 1.0)
        self.output_mean = outputs.mean(axis=0)
        self.output_scale = np.where(outputs.std(axis=0) > 1e-9, outputs.std(axis=0), 1.0)
        scaled_in = (inputs - self.input_mean) / self.input_scale
        scaled_out = (outputs - self.output_mean) / self.output_scale

        self.nets = []
        for member in range(_ENSEMBLE):
            net = MLPRegressor(
                hidden_layer_sizes=(self.hidden_units,),
                activation="tanh",
                # Second-order method: the right choice for a few dozen points.
                solver="lbfgs",
                alpha=self.alpha,
                max_iter=3000,
                random_state=self.seed + member,
            )
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", ConvergenceWarning)
                net.fit(scaled_in, scaled_out)
            self.nets.append((net.coefs_[0], net.intercepts_[0], net.coefs_[1], net.intercepts_[1]))
        return evaluate_model(self, points)

    # Storage ----------------------------------------------------------------

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "model": self.name,
            "reference_ml": self.reference_ml,
            "hidden_units": self.hidden_units,
            "alpha": self.alpha,
            "input_mean": self.input_mean.tolist(),
            "input_scale": self.input_scale.tolist(),
            "output_mean": self.output_mean.tolist(),
            "output_scale": self.output_scale.tolist(),
            "nets": [[part.tolist() for part in net] for net in self.nets],
        }
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> Self:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("model") != cls.name:
            raise ValueError(f"{path} holds a different model: {data.get('model')!r}")
        model = cls(reference_ml=float(data["reference_ml"]))
        model.hidden_units = int(data["hidden_units"])
        model.alpha = float(data["alpha"])
        model.input_mean = np.array(data["input_mean"])
        model.input_scale = np.array(data["input_scale"])
        model.output_mean = np.array(data["output_mean"])
        model.output_scale = np.array(data["output_scale"])
        model.nets = [tuple(np.array(part) for part in net) for net in data["nets"]]
        return model
