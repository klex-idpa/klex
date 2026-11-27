"""Shortcuts for working with the simulated device in tests and demos.

These are not the flows of the product (those belong to the control layer,
session S4). They do by hand what a user does on the real device: weigh what
a pump delivered, hold reference patches under the sensor, lay the card into
the photo box.
"""

from __future__ import annotations

from collections.abc import Sequence

from klex.color.lab import Lab
from klex.color.mix import Volumes, as_volumes
from klex.color.reference import ReferenceCard
from klex.color.sensor_calibration import SensorCalibration, SensorCalibrator
from klex.config import N_CHANNELS
from klex.hal.interfaces import SensorReading, average_readings
from klex.hal.pump_calibration import PumpCalibration
from klex.hal.sim import CardScene, SimHardware
from klex.vision.api import CameraCalibration, Vision


def measure(hw: SimHardware, readings: int | None = None) -> SensorReading:
    """One measurement value: the mean of several single readings (F40)."""
    count = readings or hw.world.settings.sensor.readings_per_measurement
    return average_readings([hw.sensor.read() for _ in range(count)])


def calibrate_pumps(
    hw: SimHardware, run_times_s: Sequence[float] = (5.0, 5.0, 5.0, 20.0, 20.0, 20.0)
) -> PumpCalibration:
    """Run every pump for fixed times, several times each, and "weigh" the

    result (F53, chapter 5.3). Two different run times separate flow rate and
    afterflow.
    """
    flows, afterflows = [], []
    for channel in range(N_CHANNELS):
        runs = []
        for seconds in run_times_s:
            hw.world.empty_cup()
            hw.pumps.run(channel, seconds)
            runs.append((seconds, hw.world.cup_volumes()[channel]))
        flow, afterflow = PumpCalibration.fit_runs(runs)
        flows.append(flow)
        afterflows.append(afterflow)
    hw.world.empty_cup()
    return PumpCalibration(tuple(flows), tuple(afterflows))


def calibrate_sensor(
    hw: SimHardware, calibrator: SensorCalibrator, card: ReferenceCard
) -> SensorCalibration:
    """Dark value, white value and every card patch at the measuring position (F41)."""
    hw.world.empty_cup()
    hw.world.place_under_sensor(None)
    hw.sensor.set_led(False)
    dark = measure(hw)
    hw.sensor.set_led(True)
    white = measure(hw)
    patches = []
    for patch in card.patches:
        hw.world.place_under_sensor(patch.lab)
        patches.append((measure(hw), patch.lab))
    hw.world.place_under_sensor(None)
    return calibrator.calibrate(dark, white, patches)


def calibrate_camera(hw: SimHardware, vision: Vision, card: ReferenceCard) -> CameraCalibration:
    """Lay the card into the photo box and take the calibration frame (F11)."""
    previous = hw.world.scene
    hw.world.scene = CardScene(card)
    try:
        return vision.calibrate(hw.camera.capture(), card)
    finally:
        hw.world.scene = previous


def dose(hw: SimHardware, calibration: PumpCalibration, volumes_ml: Sequence[float]) -> Volumes:
    """Dose one channel after the other (F30). Returns what the software

    believes it dosed, from the run times and the calibration (F31).
    """
    dosed = [0.0] * N_CHANNELS
    for channel, volume in enumerate(as_volumes(volumes_ml)):
        if volume <= 0:
            continue
        run = hw.pumps.run(channel, calibration.seconds_for(channel, volume))
        dosed[channel] = calibration.volume_for(channel, run.actual_s)
        if not run.completed:
            break
    return as_volumes(dosed)


def stir_and_settle(hw: SimHardware) -> None:
    """Stir, switch off, wait for the liquid to come to rest (F33)."""
    stirring = hw.world.settings.stirring
    hw.stirrer.on()
    try:
        hw.clock.sleep(stirring.stir_time_s)
    finally:
        hw.stirrer.off()
    hw.clock.sleep(stirring.settle_time_s)


def measure_lab(
    hw: SimHardware, calibrator: SensorCalibrator, calibration: SensorCalibration
) -> Lab:
    hw.sensor.set_led(True)
    return calibrator.to_lab(measure(hw), calibration)
