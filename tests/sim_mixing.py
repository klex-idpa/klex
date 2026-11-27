"""The simulated device as a test bench for model and optimizer (session S3).

Does by hand, without the control layer, what a mixing run consists of:
collect data points cumulatively (F51), train the model, then mix target
colours with first recipe and corrections. Used by the tests and runnable on its own::

    uv run python tests/sim_mixing.py [number of targets]

prints the success rate over a spread of targets for both optics modes of the
simulator.
"""

from __future__ import annotations

import functools
import sys
from dataclasses import dataclass

import numpy as np

from klex.color import (
    DataPoint,
    Lab,
    MixingModel,
    Optimizer,
    SensorCalibration,
    SensorCalibrator,
    add_volumes,
    create_optimizer,
    create_sensor_calibrator,
    default_card,
    total_ml,
)
from klex.color.mix import EMPTY, Volumes
from klex.color.training import Comparison, collection_plan, compare_models
from klex.config import Settings
from klex.hal.pump_calibration import PumpCalibration
from klex.hal.sim import SimConfig, SimHardware, create_sim_hardware
from klex.hal.sim import optics as sim_optics
from klex.hal.sim.bench import calibrate_pumps, calibrate_sensor, dose, measure, stir_and_settle

OPTICS_MODES = ("shares", "path")


@dataclass
class Bench:
    """A calibrated simulated device."""

    settings: Settings
    hw: SimHardware
    pumps: PumpCalibration
    calibrator: SensorCalibrator
    sensor: SensorCalibration

    @property
    def optics(self) -> str:
        return self.hw.world.config.optics

    def measure_point(self, cup: Volumes) -> DataPoint:
        """Measure the cup: colour and channel values.

        ``cup`` is the content the software believes is in it.
        """
        self.hw.sensor.set_led(True)
        reading = measure(self.hw)
        channels = tuple(float(v) for v in self.calibrator.normalise(reading, self.sensor))
        return DataPoint(cup, self.calibrator.to_lab(reading, self.sensor), channels)

    def collect(self, plan: list[list[Volumes]]) -> tuple[list[DataPoint], list[str]]:
        """Data collection mode (F51): several points per cup, cumulatively."""
        points, series = [], []
        for number, additions in enumerate(plan):
            self.hw.world.empty_cup()
            cup = EMPTY
            for addition in additions:
                cup = add_volumes(cup, dose(self.hw, self.pumps, addition))
                stir_and_settle(self.hw)
                points.append(self.measure_point(cup))
                series.append(f"becher-{number}")
        self.hw.world.empty_cup()
        return points, series

    def true_colour(self, volumes: Volumes | np.ndarray) -> Lab:
        """What the simulated liquids really look like, without any sensor."""
        lab = sim_optics.mix_lab(
            np.asarray(volumes, dtype=float), self.optics, self.settings.mixing.first_mix_ml
        )
        return Lab.from_array(lab)


def make_bench(optics: str = "shares", seed: int = 1, settings: Settings | None = None) -> Bench:
    settings = settings or Settings()
    hw = create_sim_hardware(settings, SimConfig(seed=seed, optics=optics))
    assert hw.initialise() == []
    pumps = calibrate_pumps(hw)
    calibrator = create_sensor_calibrator(settings)
    sensor = calibrate_sensor(hw, calibrator, default_card())
    return Bench(settings, hw, pumps, calibrator, sensor)


@dataclass
class Trained:
    bench: Bench
    points: list[DataPoint]
    series: list[str]
    comparison: Comparison
    model: MixingModel


@functools.cache
def trained(optics: str) -> Trained:
    """A device with a model trained on about 50 cumulative data points.

    Cached: collecting and training takes a moment and many tests share it.
    Tests must not change the model.
    """
    bench = make_bench(optics)
    points, series = bench.collect(collection_plan(bench.settings, cups=10, steps=5))
    comparison, model = compare_models(points, bench.settings, series, bench.sensor)
    return Trained(bench, points, series, comparison, model)


def reachable_targets(bench: Bench, n: int, seed: int) -> list[Lab]:
    """Colours the simulated liquids can really produce, from pale to deep."""
    rng = np.random.default_rng(seed)
    targets = []
    while len(targets) < n:
        dye_share = 10.0 ** rng.uniform(-1.3, -0.2)
        dyes = rng.dirichlet(np.full(4, 0.6)) * dye_share
        volumes = np.append(dyes, 1.0 - dye_share) * rng.uniform(55.0, 90.0)
        colour = bench.true_colour(volumes)
        if colour.L > 25.0:
            targets.append(colour)
    return targets


@dataclass
class MixResult:
    started: bool  # False: flagged as unreachable before the start (F22)
    reached: bool
    rounds: int
    delta_e: list[float]  # after every round
    cup_ml: Volumes
    additions: list[Volumes]

    @property
    def final_delta_e(self) -> float:
        return self.delta_e[-1]


def mix(bench: Bench, optimizer: Optimizer, target: Lab, limit: float | None = None) -> MixResult:
    """One complete mixing run: first recipe, then corrections (F50)."""
    mixing = bench.settings.mixing
    limit = mixing.delta_e_limit if limit is None else limit
    recipe = optimizer.first_recipe(target)
    if not recipe.reachable:
        return MixResult(False, False, 0, [], EMPTY, [])
    bench.hw.world.empty_cup()
    cup, additions, deltas, history = EMPTY, recipe.volumes_ml, [], []
    for _ in range(mixing.max_rounds):
        history.append(additions)
        cup = add_volumes(cup, dose(bench.hw, bench.pumps, additions))
        stir_and_settle(bench.hw)
        measured = bench.measure_point(cup).lab
        deltas.append(measured.delta_e(target))
        if deltas[-1] <= limit:
            return MixResult(True, True, len(deltas), deltas, cup, history)
        correction = optimizer.correction(target, cup, measured)
        if not correction.improves:
            break
        additions = correction.additions_ml
    return MixResult(True, False, len(deltas), deltas, cup, history)


def main(argv: list[str]) -> int:
    n = int(argv[1]) if len(argv) > 1 else 40
    for optics in OPTICS_MODES:
        run = trained(optics)
        bench = run.bench
        print(f"\nOptics mode: {optics}")
        for variant in run.comparison.variants:
            print(
                f"  {variant.name}: test mean Delta E {variant.test.mean_delta_e:.2f}, "
                f"max {variant.test.max_delta_e:.2f} ({run.comparison.n_test} held-out points)"
            )
        print(f"  in operation: {run.model.name} ({getattr(run.model, 'behaviour', '-')})")
        optimizer = create_optimizer(run.model, bench.settings)
        for limit in (bench.settings.mixing.delta_e_limit, 1.5):
            results = [mix(bench, optimizer, t, limit) for t in reachable_targets(bench, n, 7)]
            started = [r for r in results if r.started]
            reached = [r for r in started if r.reached]
            rounds = np.bincount([r.rounds for r in reached], minlength=7)[1:]
            print(
                f"  limit Delta E {limit:g}: reached {len(reached)}/{n}, "
                f"flagged unreachable {n - len(started)}, rounds needed 1..6: {rounds.tolist()}, "
                f"mean final Delta E {np.mean([r.final_delta_e for r in reached]):.2f}, "
                f"largest cup {max(total_ml(r.cup_ml) for r in started):.1f} ml"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
