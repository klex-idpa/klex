"""Shared helpers of the control tests: a calibrated simulated device with a

controller on top, and an optimizer whose answers the test dictates. The
scripted optimizer keeps these tests independent of the mixing model: they
test the flows, not the quality of a recipe.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from klex.api.db import CalibrationKind, Database
from klex.color import (
    Correction,
    Lab,
    Recipe,
    create_sensor_calibrator,
    default_card,
)
from klex.color.mix import EMPTY, Volumes
from klex.config import Settings
from klex.control import Controller, State, Status
from klex.hal.sim import SimHardware, create_sim_hardware
from klex.hal.sim.bench import calibrate_camera, calibrate_pumps, calibrate_sensor
from klex.vision import create_vision

RECIPE: Volumes = (5.0, 0.0, 5.0, 0.0, 40.0)
FAR_TARGET = Lab(35.0, 60.0, 40.0)  # nothing the scripted recipes come close to


class ScriptedOptimizer:
    """Returns the recipe and the corrections a test hands it."""

    def __init__(
        self,
        recipe_ml: Volumes = RECIPE,
        corrections: Sequence[Volumes] = (),
        repeat: bool = False,
        reachable: bool | Callable[[Lab], bool] = True,
    ) -> None:
        self.recipe_ml = recipe_ml
        self.corrections = list(corrections)
        self.repeat = repeat
        self.reachable = reachable
        self.asked = 0

    def first_recipe(self, target: Lab) -> Recipe:
        ok = self.reachable(target) if callable(self.reachable) else self.reachable
        return Recipe(
            target=target,
            aimed_at=target.lighter(5.0),
            volumes_ml=self.recipe_ml,
            predicted=target,
            expected_delta_e=1.0 if ok else 25.0,
            delta_e_to_target=5.0,
            reachable=ok,
        )

    def correction(self, target: Lab, cup_ml, measured: Lab | None = None) -> Correction:
        current = measured.delta_e(target)
        index = self.asked
        self.asked += 1
        if index >= len(self.corrections):
            if not (self.repeat and self.corrections):
                return Correction(EMPTY, measured, current, current, improves=False)
            index = len(self.corrections) - 1
        return Correction(self.corrections[index], measured, current - 1.0, current, improves=True)


@dataclass
class Rig:
    settings: Settings
    hw: SimHardware
    db: Database
    controller: Controller
    states: list[State] = field(default_factory=list)

    def wait(self, timeout: float = 20.0) -> Status:
        return self.controller.wait_idle(timeout)

    def on_state(self, state: State, action: Callable[[], None]) -> None:
        """Run ``action`` once, the first time ``state`` is entered."""
        done = []

        def listener(status: Status) -> None:
            if status.state is state and not done:
                done.append(True)
                action()

        self.controller.subscribe(listener)

    def measured_colour(self, recipe_ml: Volumes = RECIPE) -> Lab:
        """What the device itself measures for a recipe: a target it can reach."""
        c = self.controller
        c.start_data_capture(series="probe")
        c.add_data_point(recipe_ml)
        lab = self.wait().last_measurement
        c.end_session()
        self.hw.world.empty_cup()
        return lab


class Rigs:
    def __init__(self) -> None:
        self._controllers: list[Controller] = []

    def make(
        self,
        overrides: dict | None = None,
        optimizer=None,
        calibrated: bool = True,
        heartbeat: bool = False,
        factories: bool = False,
        db: Database | None = None,
        start: bool = True,
        card=None,
    ) -> Rig:
        merged = {"control": {} if heartbeat else {"heartbeat_timeout_s": 0.0}}
        for group, values in (overrides or {}).items():
            merged.setdefault(group, {}).update(values)
        settings = Settings().with_overrides(merged)
        hw = create_sim_hardware(settings)
        db = db or Database(":memory:")
        if calibrated:
            seed_calibrations(hw, db, settings)
        if optimizer is None and not factories:
            optimizer = ScriptedOptimizer()
        controller = Controller(settings, hw, db, optimizer=optimizer, card=card)
        self._controllers.append(controller)
        rig = Rig(settings, hw, db, controller)
        controller.subscribe(
            lambda s: rig.states.append(s.state) if rig.states[-1:] != [s.state] else None
        )
        if start:
            controller.startup()
        return rig

    def close(self) -> None:
        for controller in self._controllers:
            controller.shutdown()


def seed_calibrations(hw: SimHardware, db: Database, settings: Settings) -> None:
    """Calibrate the way a user would have done before, and store the results."""
    assert hw.initialise() == []
    card = default_card()
    at = hw.clock.wall()
    db.save_calibration(CalibrationKind.PUMP, calibrate_pumps(hw).to_dict(), at=at)
    sensor = calibrate_sensor(hw, create_sensor_calibrator(settings), card)
    db.save_calibration(CalibrationKind.SENSOR, sensor.to_dict(), at=at)
    camera = calibrate_camera(hw, create_vision(settings), card)
    db.save_calibration(CalibrationKind.CAMERA, camera.to_dict(), at=at)
    hw.sensor.set_led(False)
