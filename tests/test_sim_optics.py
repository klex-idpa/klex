"""The two optics of the virtual cup: colour from shares or from the light path."""

from __future__ import annotations

import numpy as np
import pytest

from klex.color import create_sensor_calibrator, default_card
from klex.config import Settings
from klex.hal import create_hardware
from klex.hal.sim import SimConfig, SimHardware, SimWorld, create_sim_hardware
from klex.hal.sim.bench import calibrate_pumps, calibrate_sensor, dose, measure, measure_lab
from klex.hal.sim.bench import stir_and_settle as stir

MIX = (4.0, 2.0, 6.0, 1.0, 37.0)  # 50 ml, the first mix volume


def _device(optics: str) -> SimHardware:
    hw = create_sim_hardware(config=SimConfig(optics=optics))
    assert hw.initialise() == []
    return hw


def _lab_after(hw: SimHardware, calibrator, calibration, channel: int, ml: float):
    pumps = calibrate_pumps(hw)
    hw.world.fill_cup(MIX)
    before = measure_lab(hw, calibrator, calibration)
    dose(hw, pumps, [ml if i == channel else 0.0 for i in range(5)])
    stir(hw)
    return before, measure_lab(hw, calibrator, calibration)


@pytest.fixture(params=["shares", "path"])
def mode(request) -> str:
    return request.param


def test_default_is_shares(monkeypatch):
    monkeypatch.delenv("KLEX_SIM_OPTICS", raising=False)
    assert SimConfig().optics == "shares"
    assert create_sim_hardware().world.config.optics == "shares"


def test_path_mode_water_does_not_lighten():
    hw = _device("path")
    calibrator = create_sensor_calibrator(hw.world.settings)
    calibration = calibrate_sensor(hw, calibrator, default_card())
    hw.world.fill_cup(MIX)
    hw.sensor.set_led(True)
    raw_before = measure(hw).as_array()

    before, after = _lab_after(hw, calibrator, calibration, channel=4, ml=40.0)
    # Nearly unchanged: only measurement noise is left.
    assert after.delta_e(before) < 0.5
    assert abs(after.L - before.L) < 0.3

    hw.world.empty_cup()
    hw.world.fill_cup(tuple(v + (40.0 if i == 4 else 0.0) for i, v in enumerate(MIX)))
    assert measure(hw).as_array() == pytest.approx(raw_before, rel=0.02)


def test_shares_mode_water_lightens():
    hw = _device("shares")
    calibrator = create_sensor_calibrator(hw.world.settings)
    calibration = calibrate_sensor(hw, calibrator, default_card())
    before, after = _lab_after(hw, calibrator, calibration, channel=4, ml=40.0)
    assert after.L > before.L + 5
    assert after.delta_e(before) > 5


@pytest.mark.parametrize(
    ("channel", "check"),
    [
        (0, lambda b, a: a.L < b.L - 2 and a.b < b.b - 3),  # cyan: darker, bluer
        (1, lambda b, a: a.L < b.L - 2 and a.a > b.a + 5),  # magenta: darker, redder
        (2, lambda b, a: a.b > b.b + 5),  # yellow: yellower
        (3, lambda b, a: a.L < b.L - 5),  # black: darker
    ],
)
def test_adding_dye_darkens_and_tints_in_both_modes(mode, channel, check):
    hw = _device(mode)
    calibrator = create_sensor_calibrator(hw.world.settings)
    calibration = calibrate_sensor(hw, calibrator, default_card())
    before, after = _lab_after(hw, calibrator, calibration, channel, ml=5.0)
    assert check(before, after), (before, after)


def test_path_mode_dye_acts_more_strongly_than_in_shares_mode():
    # In "shares" mode the added dye also dilutes what is there; in "path"
    # mode it only adds to the light path.
    drops = {}
    for optics in ("shares", "path"):
        world = SimWorld(config=SimConfig(optics=optics))
        world.fill_cup(MIX)
        before = world.true_lab()
        world.fill_cup((0.0, 0.0, 0.0, 10.0, 0.0))
        drops[optics] = before.L - world.true_lab().L
    assert drops["path"] > drops["shares"] > 0


def test_both_modes_agree_at_the_first_mix_volume():
    settings = Settings()
    assert sum(MIX) == settings.mixing.first_mix_ml
    labs = []
    for optics in ("shares", "path"):
        world = SimWorld(settings, SimConfig(optics=optics))
        world.fill_cup(MIX)
        labs.append(world.true_lab())
    assert labs[0].as_tuple() == pytest.approx(labs[1].as_tuple())

    # Half the amount of the same mix: same colour by shares, lighter by path.
    half = []
    for optics in ("shares", "path"):
        world = SimWorld(settings, SimConfig(optics=optics))
        world.fill_cup(tuple(v / 2 for v in MIX))
        half.append(world.true_lab())
    assert half[0].as_tuple() == pytest.approx(labs[0].as_tuple())
    assert half[1].L > labs[1].L + 3


def test_reference_volume_follows_the_settings():
    settings = Settings().with_overrides({"mixing": {"first_mix_ml": 25.0}})
    worlds = [SimWorld(settings, SimConfig(optics=o)) for o in ("shares", "path")]
    for world in worlds:
        world.fill_cup(tuple(v / 2 for v in MIX))
    assert worlds[0].true_lab().as_tuple() == pytest.approx(worlds[1].true_lab().as_tuple())


def test_empty_cup_is_white_and_unstirred_is_off(mode):
    hw = _device(mode)
    assert hw.world.true_lab().as_tuple() == pytest.approx((100.0, 0.0, 0.0), abs=0.05)
    hw.sensor.set_led(True)
    white = measure(hw).as_array()
    hw.world.fill_cup(MIX)
    stirred = measure(hw).as_array()
    assert np.all(stirred < white)
    hw.pumps.run(1, 6.0)
    hw.pumps.run(3, 2.0)
    unstirred = measure(hw).as_array()
    stir(hw)
    mixed = measure(hw).as_array()
    assert np.abs(unstirred[:8] / mixed[:8] - 1).max() > 0.1


def test_mode_from_environment(monkeypatch):
    monkeypatch.setenv("KLEX_HW", "sim")
    monkeypatch.delenv("KLEX_SIM_OPTICS", raising=False)
    assert create_hardware().world.config.optics == "shares"
    monkeypatch.setenv("KLEX_SIM_OPTICS", " Path ")
    assert create_hardware().world.config.optics == "path"
    assert create_sim_hardware().world.config.optics == "path"
    # An explicit configuration wins over the environment.
    assert create_sim_hardware(config=SimConfig()).world.config.optics == "shares"
    monkeypatch.setenv("KLEX_SIM_OPTICS", "depth")
    with pytest.raises(ValueError):
        create_hardware()


def test_unknown_mode_is_rejected():
    with pytest.raises(ValueError):
        SimConfig(optics="depth")
