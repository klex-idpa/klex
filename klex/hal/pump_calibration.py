"""Calibrated delivery of the pumps: converts between ml and run time (F31)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from klex.config import N_CHANNELS, Settings


@dataclass(frozen=True)
class PumpCalibration:
    """Delivery model per channel: ``volume = flow * seconds + afterflow``.

    ``afterflow_ml`` is what still runs out after the pump stops. A
    calibration with a single run time cannot separate the two; it then stores
    the mean flow including afterflow and an afterflow of 0.
    """

    flow_ml_per_s: tuple[float, ...]
    afterflow_ml: tuple[float, ...] = (0.0,) * N_CHANNELS

    def __post_init__(self) -> None:
        if len(self.flow_ml_per_s) != N_CHANNELS or len(self.afterflow_ml) != N_CHANNELS:
            raise ValueError(f"a pump calibration needs {N_CHANNELS} values per field")
        if any(f <= 0 for f in self.flow_ml_per_s):
            raise ValueError("flow rates must be positive")
        if any(a < 0 for a in self.afterflow_ml):
            raise ValueError("afterflow must not be negative")

    @classmethod
    def nominal(cls, settings: Settings) -> PumpCalibration:
        """The uncalibrated starting point from the settings."""
        return cls(
            flow_ml_per_s=(settings.dosing.nominal_flow_ml_per_s,) * N_CHANNELS,
            afterflow_ml=(settings.dosing.nominal_afterflow_ml,) * N_CHANNELS,
        )

    def seconds_for(self, channel: int, volume_ml: float) -> float:
        """Run time that delivers ``volume_ml``. 0 for amounts the afterflow

        alone already exceeds.
        """
        if volume_ml < 0:
            raise ValueError("volume must not be negative")
        if volume_ml == 0:
            return 0.0
        return max(0.0, (volume_ml - self.afterflow_ml[channel]) / self.flow_ml_per_s[channel])

    def volume_for(self, channel: int, seconds: float) -> float:
        """Volume a run of ``seconds`` delivered, afterflow included."""
        if seconds <= 0:
            return 0.0
        return self.flow_ml_per_s[channel] * seconds + self.afterflow_ml[channel]

    def with_channel(
        self, channel: int, flow_ml_per_s: float, afterflow_ml: float = 0.0
    ) -> PumpCalibration:
        """Copy with one channel replaced, after calibrating that pump (F53)."""
        flow = list(self.flow_ml_per_s)
        after = list(self.afterflow_ml)
        flow[channel] = float(flow_ml_per_s)
        after[channel] = float(afterflow_ml)
        return PumpCalibration(tuple(flow), tuple(after))

    @staticmethod
    def flow_from_run(seconds: float, measured_ml: float) -> float:
        """Flow rate from one calibration run and the amount the user measured."""
        if seconds <= 0 or measured_ml <= 0:
            raise ValueError("run time and measured amount must be positive")
        return measured_ml / seconds

    @staticmethod
    def fit_runs(runs: Sequence[tuple[float, float]]) -> tuple[float, float]:
        """Flow rate and afterflow from several (seconds, measured ml) runs.

        With at least two different run times a straight line is fitted,
        otherwise the mean flow is returned with an afterflow of 0.
        """
        if not runs:
            raise ValueError("no calibration runs")
        times = [t for t, _ in runs]
        volumes = [v for _, v in runs]
        if max(times) - min(times) < 1e-9:
            return (sum(volumes) / sum(times), 0.0)
        n = len(runs)
        mean_t = sum(times) / n
        mean_v = sum(volumes) / n
        slope = sum((t - mean_t) * (v - mean_v) for t, v in runs) / sum(
            (t - mean_t) ** 2 for t in times
        )
        return (slope, max(0.0, mean_v - slope * mean_t))

    def to_dict(self) -> dict:
        return {
            "flow_ml_per_s": list(self.flow_ml_per_s),
            "afterflow_ml": list(self.afterflow_ml),
        }

    @classmethod
    def from_dict(cls, data: dict) -> PumpCalibration:
        return cls(
            flow_ml_per_s=tuple(float(v) for v in data["flow_ml_per_s"]),
            afterflow_ml=tuple(float(v) for v in data["afterflow_ml"]),
        )
