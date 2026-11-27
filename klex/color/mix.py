"""Cup contents and recipes as plain data: five volumes in ml, in channel order."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from klex.config import N_CHANNELS

Volumes = tuple[float, ...]
"""Volume per channel in ml, always ``N_CHANNELS`` entries."""

EMPTY: Volumes = (0.0,) * N_CHANNELS


def as_volumes(values: Sequence[float] | np.ndarray) -> Volumes:
    """Validate and normalise to a tuple of five floats that are not negative."""
    volumes = tuple(float(v) for v in values)
    if len(volumes) != N_CHANNELS:
        raise ValueError(f"expected {N_CHANNELS} volumes, got {len(volumes)}")
    if any(v < 0 or v != v for v in volumes):
        raise ValueError("volumes must not be negative")
    return volumes


def total_ml(volumes: Sequence[float]) -> float:
    return float(sum(volumes))


def fractions_of(volumes: Sequence[float] | np.ndarray) -> np.ndarray:
    """Shares of the five liquids, summing to 1. An empty cup is an error."""
    array = np.asarray(as_volumes(volumes), dtype=float)
    total = array.sum()
    if total <= 0:
        raise ValueError("an empty cup has no composition")
    return array / total


def add_volumes(a: Sequence[float], b: Sequence[float]) -> Volumes:
    return as_volumes(np.asarray(as_volumes(a)) + np.asarray(as_volumes(b)))
