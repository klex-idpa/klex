"""Bring a fresh simulated device to the state the tests need.

On the real device the team calibrates and collects data by hand, following
``docs/kalibrierung.md``. In simulation the same steps run here, through the
same guided flows of the Controller, with the simulator playing the person.
"""

from __future__ import annotations

from klex.config import N_CHANNELS
from klex.control import Mode
from klex.hal.sim import CardScene, ObjectScene
from klex.protokoll.bench import Bench

# Runs per pump: long and short ones take turns (F53).
_PUMP_RUNS = 4
# Cups of the collection plan to fill (F51).
_CUPS = 10


def prepare_simulated_device(bench: Bench) -> str:
    """Calibrate pumps, camera and sensor, collect data points, fit the model.

    Returns the message of the model training.
    """
    c, hw = bench.controller, bench.hw
    world = hw.world

    for channel in range(N_CHANNELS):
        c.start_pump_calibration(channel)
        for _ in range(_PUMP_RUNS):
            world.empty_cup()
            c.run_pump_calibration()
            bench.done()
            c.enter_pump_amount(world.cup_volumes()[channel])
        c.save_calibration()
    world.empty_cup()

    if bench.settings.control.camera_calibration_default == "patches":
        # Flat frame of the empty box, then one strip of the fan after the other.
        c.start_patch_calibration()
        world.scene = ObjectScene()
        c.capture_flat_frame()
        bench.done()
        for index, patch in enumerate(c.card.patches):
            world.scene = ObjectScene(((patch.lab, 1.0),), coverage=0.3)
            c.capture_patch(index)
            bench.done()
        c.finish_patch_calibration()
        status = bench.done()
        if not (status.calibration and status.calibration.saved):
            raise RuntimeError(f"camera calibration failed: {status.message}")
        c.end_session()
    else:
        c.start_camera_calibration()
        world.scene = CardScene(c.card)
        c.capture_camera_calibration()
        bench.done()
        c.save_calibration()
    world.scene = ObjectScene()

    c.start_sensor_calibration()
    for _ in range(2):  # dark value, then white ground
        c.measure_sensor_step()
        bench.done()
    for patch in c.card.patches:
        world.place_under_sensor(patch.lab)
        c.measure_sensor_step()
        bench.done()
    world.place_under_sensor(None)
    c.save_calibration()

    c.start_data_capture(series="vorbereitung")
    for _ in range(_CUPS):
        while c.status().prompt is None:
            c.add_data_point()
            bench.done()
        world.empty_cup()
        c.confirm_cup_change()
    c.end_session()

    c.retrain_model()
    status = bench.done()
    assert status.mode is Mode.NONE
    if not (status.model and status.model.fitted):
        raise RuntimeError(f"model training failed: {status.message}")
    return status.message or ""
