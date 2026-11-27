"""The virtual device behaves plausibly enough to develop against."""

from __future__ import annotations

import time

import numpy as np
import pytest

from klex.color import Lab, create_sensor_calibrator, default_card
from klex.hal import PumpCalibration, average_readings
from klex.hal.sim import CardScene, ObjectScene, SimConfig, create_sim_hardware
from klex.hal.sim.bench import (
    calibrate_pumps,
    calibrate_sensor,
    dose,
    measure,
    measure_lab,
    stir_and_settle,
)


@pytest.fixture
def sensor_setup(hw, settings):
    calibrator = create_sensor_calibrator(settings)
    return calibrator, calibrate_sensor(hw, calibrator, default_card())


def test_dose_stir_measure_and_colour_moves_as_expected(hw, settings, sensor_setup):
    """Dosed, stirred and measured by hand, the colour moves the way the recipe says."""
    calibrator, calibration = sensor_setup
    pumps = calibrate_pumps(hw)

    # A recipe is dosed one pump at a time.
    flowing: set[int | None] = set()
    for t in np.arange(0.25, 60.0, 0.25):
        hw.clock.call_later(float(t), lambda: flowing.add(hw.world.pump_flowing()))
    believed = dose(hw, pumps, (4.0, 2.0, 6.0, 0.0, 38.0))
    assert flowing >= {0, 1, 2, 4} and 3 not in flowing
    assert hw.world.cup_volumes() == pytest.approx(believed, rel=0.03, abs=0.15)

    stir_and_settle(hw)
    first = measure_lab(hw, calibrator, calibration)
    assert 0 < first.L < 100

    def add(channel: int, ml: float) -> Lab:
        dose(hw, pumps, [ml if i == channel else 0.0 for i in range(5)])
        stir_and_settle(hw)
        return measure_lab(hw, calibrator, calibration)

    more_cyan = add(0, 6.0)
    assert more_cyan.L < first.L - 2  # darker
    assert more_cyan.b < first.b - 4  # bluer
    assert more_cyan.a < first.a  # greener

    more_magenta = add(1, 6.0)
    assert more_magenta.a > more_cyan.a + 8  # redder
    assert more_magenta.L < more_cyan.L

    more_yellow = add(2, 8.0)
    assert more_yellow.b > more_magenta.b + 8  # yellower

    more_black = add(3, 3.0)
    assert more_black.L < more_yellow.L - 4  # darker

    more_water = add(4, 25.0)
    if hw.world.config.optics == "shares":
        assert more_water.L > more_black.L + 3  # diluted, lighter
    else:
        # Seen through the whole depth, water changes nothing (KLEX_SIM_OPTICS=path).
        assert more_water.delta_e(more_black) < 0.5


def test_pump_calibration_finds_the_true_flow(hw, settings):
    # F31, F53: the true flow differs from nominal, calibration finds it.
    nominal = settings.dosing.nominal_flow_ml_per_s
    true_flow = hw.world.true_flow_ml_per_s
    assert max(abs(true_flow - nominal)) > 0.03 * nominal

    calibration = calibrate_pumps(hw)
    assert calibration.flow_ml_per_s == pytest.approx(true_flow, rel=0.02)
    # The afterflow is small against the scatter of the runs, so it is only
    # found roughly.
    assert all(0.0 <= a < 0.25 for a in calibration.afterflow_ml)
    assert sum(calibration.afterflow_ml) > 0.0

    # T03: five times 20 ml per channel, each within the tolerance (F34).
    for channel in range(5):
        for _ in range(5):
            hw.world.empty_cup()
            dose(hw, calibration, [20.0 if i == channel else 0.0 for i in range(5)])
            delivered = hw.world.cup_volumes()[channel]
            assert delivered == pytest.approx(20.0, rel=settings.dosing.tolerance)


def test_uncalibrated_dosing_is_visibly_off(hw, settings):
    hw.pumps.run(2, 20.0)
    assert abs(hw.world.cup_volumes()[2] - 20.0) > 1.0


def test_single_run_calibration_and_helpers():
    assert PumpCalibration.flow_from_run(20.0, 19.0) == pytest.approx(0.95)
    flow, afterflow = PumpCalibration.fit_runs([(5.0, 5.3), (20.0, 20.3)])
    assert (flow, afterflow) == pytest.approx((1.0, 0.3))
    assert PumpCalibration.fit_runs([(20.0, 19.0), (20.0, 21.0)]) == pytest.approx((1.0, 0.0))
    calibration = PumpCalibration((1.0,) * 5).with_channel(1, 0.5, 0.2)
    assert calibration.seconds_for(1, 10.2) == pytest.approx(20.0)
    assert calibration.volume_for(1, 20.0) == pytest.approx(10.2)
    assert calibration.seconds_for(1, 0.1) == 0.0
    assert calibration.volume_for(1, 0.0) == 0.0
    assert PumpCalibration.from_dict(calibration.to_dict()) == calibration
    with pytest.raises(ValueError):
        PumpCalibration((1.0, 1.0))
    with pytest.raises(ValueError):
        PumpCalibration((1.0, 1.0, 0.0, 1.0, 1.0))


def test_reading_without_stirring_is_off(hw, settings, sensor_setup):
    # F33, T09
    calibrator, calibration = sensor_setup
    hw.world.fill_cup((3.0, 1.0, 4.0, 1.0, 31.0))
    truth = measure_lab(hw, calibrator, calibration)

    hw.pumps.run(1, 6.0)
    hw.pumps.run(3, 2.0)
    assert hw.world.unmixed_share() > 0.1
    unstirred = measure_lab(hw, calibrator, calibration)

    stir_and_settle(hw)
    stirred = measure_lab(hw, calibrator, calibration)
    assert hw.world.unmixed_share() < 0.01
    assert unstirred.delta_e(stirred) > 3.0
    assert stirred.delta_e(truth) > 3.0  # the addition really changed the colour

    # T09: more stirring changes nothing any more.
    hw.stirrer.on()
    hw.clock.sleep(settings.stirring.extra_stir_time_s)
    hw.stirrer.off()
    hw.clock.sleep(settings.stirring.settle_time_s)
    again = measure_lab(hw, calibrator, calibration)
    assert again.delta_e(stirred) < settings.stirring.extra_stir_delta_e


def test_reading_while_stirring_is_noisier(hw, sensor_setup):
    hw.world.fill_cup((3.0, 1.0, 4.0, 1.0, 31.0))
    hw.sensor.set_led(True)

    def spread() -> float:
        values = np.array([hw.sensor.read().as_array() for _ in range(40)])
        return float(np.mean(values.std(axis=0) / values.mean(axis=0)))

    calm = spread()
    hw.stirrer.on()
    hw.clock.sleep(2.0)
    assert spread() > 5 * calm
    hw.stirrer.off()
    hw.clock.sleep(hw.world.settings.stirring.settle_time_s)
    assert spread() < 2 * calm


def test_dark_and_white_readings(hw):
    # F41
    hw.sensor.set_led(False)
    dark = measure(hw)
    hw.sensor.set_led(True)
    white = measure(hw)
    assert not dark.led_on and white.led_on
    assert dark.as_array().max() < 50
    assert white.as_array().min() > 1000
    hw.world.fill_cup((0.0, 0.0, 0.0, 10.0, 40.0))
    assert np.all(measure(hw).as_array() < white.as_array())


def test_repeated_measurements_scatter_little(hw, settings, sensor_setup):
    # T05
    calibrator, calibration = sensor_setup
    hw.world.fill_cup((5.0, 3.0, 8.0, 1.0, 33.0))
    labs = [measure_lab(hw, calibrator, calibration) for _ in range(10)]
    assert max(a.delta_e(b) for a in labs for b in labs) < settings.sensor.repeat_delta_e


def test_reference_patch_under_the_sensor(hw, sensor_setup):
    calibrator, calibration = sensor_setup
    assert calibration.residual_delta_e < 1.0
    patch = default_card().patches[12].lab  # blue
    hw.world.place_under_sensor(patch)
    assert measure_lab(hw, calibrator, calibration).delta_e(patch) < 1.5
    hw.world.place_under_sensor(None)
    assert measure_lab(hw, calibrator, calibration).delta_e(Lab(100.0, 0.0, 0.0)) < 1.5


def test_average_readings():
    from klex.hal import SensorReading

    a = SensorReading.from_array(range(10))
    b = SensorReading.from_array(range(2, 12))
    assert average_readings([a, b]).as_array() == pytest.approx(np.arange(1, 11))
    with pytest.raises(ValueError):
        average_readings([])
    with pytest.raises(ValueError):
        SensorReading.from_array([1.0, 2.0])


def test_camera_frames(hw):
    width, height = hw.world.config.camera_resolution
    red, blue = Lab.from_hex("#c0392b"), Lab.from_hex("#2980b9")
    hw.world.scene = ObjectScene(((red, 2.0), (blue, 1.0)))
    frame = hw.camera.capture()
    assert frame.shape == (height, width, 3) and frame.dtype == np.uint8

    centre_left = frame[height // 2, width // 2 - width // 6].astype(float)
    centre_right = frame[height // 2, width // 2 + width // 4].astype(float)
    assert centre_left[0] > centre_left[2] + 40  # red area
    assert centre_right[2] > centre_right[0] + 40  # blue area
    # The camera does not deliver sRGB: that is what F11 has to correct.
    assert np.abs(centre_left - np.array(red.to_srgb8())).max() > 8

    # Two frames of the same scene differ by noise only.
    other = hw.camera.capture().astype(float)
    assert 0 < np.abs(other - frame).mean() < 3

    hw.world.scene = CardScene(default_card())
    card_frame = hw.camera.capture()
    x0, y0, x1, y1 = default_card().cell_box(18, width, height)  # white patch
    assert card_frame[y0:y1, x0:x1].mean() > 200


def test_ten_minutes_pass_in_milliseconds(hw):
    started = time.perf_counter()
    t0, wall0 = hw.clock.now(), hw.clock.wall()
    for _ in range(60):
        hw.pumps.run(4, 1.0)
        hw.clock.sleep(9.0)
    assert hw.clock.now() - t0 == pytest.approx(600.0)
    assert (hw.clock.wall() - wall0).total_seconds() == pytest.approx(600.0)
    assert wall0.tzinfo is not None
    assert time.perf_counter() - started < 0.5


def test_cancelled_sleep_returns_early(hw):
    import threading

    cancel = threading.Event()
    hw.clock.call_later(3.0, cancel.set)
    t0 = hw.clock.now()
    assert hw.clock.sleep(10.0, cancel) is False
    assert hw.clock.now() - t0 == pytest.approx(3.0)
    assert hw.clock.sleep(1.0) is True
    with pytest.raises(ValueError):
        hw.clock.sleep(-1.0)


def test_speed_factor_follows_real_time():
    # The volume is exact however busy the host is (see test_sim_time.py), so
    # only a lower bound on the real time is asserted.
    reference = create_sim_hardware()
    reference.initialise()
    reference.pumps.run(0, 10.0)

    hw = create_sim_hardware(config=SimConfig(speed=200.0))
    hw.initialise()
    started = time.perf_counter()
    run = hw.pumps.run(0, 10.0)
    elapsed = time.perf_counter() - started
    assert run.completed and run.actual_s == 10.0
    assert elapsed >= 10.0 / 200.0
    assert hw.world.cup_volumes()[0] == pytest.approx(reference.world.cup_volumes()[0], rel=1e-9)


def test_same_seed_same_device():
    def run_once() -> tuple:
        hw = create_sim_hardware()
        hw.initialise()
        hw.pumps.run(0, 3.0)
        hw.sensor.set_led(True)
        return hw.world.cup_volumes(), hw.sensor.read()

    assert run_once() == run_once()


def test_world_hand_controls(hw):
    hw.world.fill_cup((1.0, 0.0, 0.0, 0.0, 9.0))
    assert hw.world.total_volume() == pytest.approx(10.0)
    assert hw.world.true_lab().L < 100
    hw.world.empty_cup()
    assert hw.world.total_volume() == 0.0
    assert hw.world.true_lab().as_tuple() == pytest.approx((100.0, 0.0, 0.0), abs=0.05)
    with pytest.raises(ValueError):
        hw.world.fill_cup((1.0, -1.0, 0.0, 0.0, 0.0))
