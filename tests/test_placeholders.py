"""The seams for S2 and S3: each interface has a working stand-in behind it."""

from __future__ import annotations

import numpy as np
import pytest

from klex.color import (
    DataPoint,
    Lab,
    SensorCalibration,
    create_mixing_model,
    create_optimizer,
    create_sensor_calibrator,
    default_card,
    evaluate_model,
    fractions_of,
    total_ml,
)
from klex.color.mix import add_volumes, as_volumes
from klex.color.model import MODEL_FILE_NAME
from klex.config import Settings
from klex.hal.sim import ObjectScene
from klex.hal.sim.bench import calibrate_camera, calibrate_sensor, measure
from klex.vision import CameraCalibration, create_vision


def test_volume_helpers():
    assert as_volumes([1, 2, 3, 4, 5]) == (1.0, 2.0, 3.0, 4.0, 5.0)
    assert fractions_of((10, 0, 0, 0, 30)) == pytest.approx([0.25, 0, 0, 0, 0.75])
    assert add_volumes((1, 0, 0, 0, 0), (1, 2, 0, 0, 0)) == (2.0, 2.0, 0.0, 0.0, 0.0)
    assert total_ml((1, 2, 3, 4, 5)) == 15.0
    for bad in ([1, 2, 3], [1, 2, 3, 4, -5], [1, 2, 3, 4, float("nan")]):
        with pytest.raises(ValueError):
            as_volumes(bad)
    with pytest.raises(ValueError):
        fractions_of((0, 0, 0, 0, 0))


# Mixing model ---------------------------------------------------------------


def test_model_predicts_plausible_colours(settings):
    model = create_mixing_model(settings)
    water = model.predict((0, 0, 0, 0, 1))
    assert water.as_tuple() == pytest.approx((100.0, 0.0, 0.0), abs=0.1)
    cyan = model.predict((0.3, 0, 0, 0, 0.7))
    magenta = model.predict((0, 0.3, 0, 0, 0.7))
    yellow = model.predict((0, 0, 0.3, 0, 0.7))
    black = model.predict((0, 0, 0, 0.3, 0.7))
    assert cyan.b < -5 and cyan.a < 0
    assert magenta.a > 15
    assert yellow.b > 15
    assert black.L < 65 and abs(black.a) < 2 and abs(black.b) < 2
    many = model.predict_many(np.array([[0.3, 0, 0, 0, 0.7], [0, 0, 0, 0, 1]]))
    assert many.shape == (2, 3)
    assert many[0] == pytest.approx(cyan.as_tuple())


def _sim_points(hw, n: int, seed: int) -> list[DataPoint]:
    """Data points with the true colour of the simulated liquids."""
    rng = np.random.default_rng(seed)
    points = []
    for _ in range(n):
        hw.world.empty_cup()
        hw.world.fill_cup(rng.dirichlet(np.full(5, 0.6)) * 50.0)
        points.append(DataPoint(hw.world.cup_volumes(), hw.world.true_lab()))
    return points


def test_model_fit_save_load(hw, settings, tmp_path):
    # F20, T06: train on one part of the data, check on the rest.
    model = create_mixing_model(settings)
    train, check = _sim_points(hw, 60, seed=1), _sim_points(hw, 20, seed=2)
    before = evaluate_model(model, check)
    report = model.fit(train)
    after = evaluate_model(model, check)
    assert report.n_points == 60
    assert after.mean_delta_e < before.mean_delta_e
    assert after.max_delta_e >= after.mean_delta_e > 0

    file = tmp_path / "models" / "model.json"
    model.save(file)
    loaded = type(model).load(file)
    assert loaded.name == model.name
    assert loaded.predict(check[0].fractions()) == model.predict(check[0].fractions())

    with pytest.raises(ValueError):
        model.fit(train[:2])
    with pytest.raises(ValueError):
        evaluate_model(model, [])


def test_saved_model_is_used_in_operation(hw, tmp_path):
    settings = Settings().with_overrides({"paths": {"data_dir": str(tmp_path)}})
    model = create_mixing_model(settings)
    model.fit(_sim_points(hw, 30, seed=3))
    model.save(settings.paths.models_dir / MODEL_FILE_NAME)
    again = create_mixing_model(settings)
    mix = (0.2, 0.1, 0.3, 0.0, 0.4)
    assert again.predict(mix) == model.predict(mix)
    assert again.predict(mix) != create_mixing_model(Settings()).predict(mix)


# Optimizer ------------------------------------------------------------------


@pytest.fixture
def optimizer(settings):
    return create_optimizer(create_mixing_model(settings), settings)


@pytest.mark.parametrize("hex_colour", ["#6fa8dc", "#7d6b3a", "#b0c4a0", "#d9a0b0"])
def test_first_recipe_respects_the_constraints(optimizer, settings, hex_colour):
    target = Lab.from_hex(hex_colour)
    recipe = optimizer.first_recipe(target)
    mixing = settings.mixing
    # F21, F32
    assert all(v >= 0 for v in recipe.volumes_ml)
    assert recipe.total_ml == pytest.approx(mixing.first_mix_ml)
    assert all(v == 0 or v >= mixing.min_dose_ml for v in recipe.volumes_ml)
    # F23: aimed at a lighter colour.
    assert recipe.target == target
    assert recipe.aimed_at == Lab(target.L + mixing.lightness_offset, target.a, target.b)
    # F22
    assert recipe.predicted == optimizer.model.predict(fractions_of(recipe.volumes_ml))
    assert recipe.first_mix_delta_e == pytest.approx(recipe.predicted.delta_e(recipe.aimed_at))
    assert recipe.delta_e_to_target == pytest.approx(recipe.predicted.delta_e(target))
    # Reachability is judged against the real target, without the lightening.
    assert recipe.reachable and recipe.expected_delta_e < 3.0
    assert recipe.first_mix_delta_e < 3.0
    # Same question, same answer.
    assert optimizer.first_recipe(target) == recipe


def test_unreachable_colour_is_flagged(optimizer, settings):
    # F22, T08: no mix of transparent inks gives a saturated pure red.
    recipe = optimizer.first_recipe(Lab.from_hex("#ff0000"))
    assert recipe.expected_delta_e > settings.mixing.unreachable_delta_e
    assert not recipe.reachable
    assert recipe.total_ml == pytest.approx(settings.mixing.first_mix_ml)


def test_correction_only_adds_and_gets_closer(optimizer, settings):
    # F43
    target = Lab.from_hex("#5f8fb5")
    cup = (4.0, 1.0, 0.5, 0.0, 44.5)
    measured = optimizer.model.predict(fractions_of(cup))
    correction = optimizer.correction(target, cup, measured)
    assert correction.improves
    assert all(v >= 0 for v in correction.additions_ml)
    assert 0 < correction.total_ml <= settings.mixing.max_volume_ml - total_ml(cup) + 1e-9
    assert correction.current_delta_e == pytest.approx(measured.delta_e(target))
    assert correction.expected_delta_e < correction.current_delta_e
    after = optimizer.model.predict(fractions_of(add_volumes(cup, correction.additions_ml)))
    assert after.delta_e(target) == pytest.approx(correction.expected_delta_e, abs=1e-6)


def test_correction_uses_the_measurement(optimizer):
    target = Lab.from_hex("#5f8fb5")
    cup = (10.0, 3.0, 1.0, 0.0, 36.0)
    modelled = optimizer.model.predict(fractions_of(cup))
    darker = Lab(modelled.L - 6, modelled.a, modelled.b)
    plain = optimizer.correction(target, cup)
    informed = optimizer.correction(target, cup, darker)
    assert plain.current_delta_e == pytest.approx(modelled.delta_e(target))
    assert informed.current_delta_e == pytest.approx(darker.delta_e(target))
    assert informed.additions_ml != plain.additions_ml


def test_no_correction_when_no_addition_gets_closer(optimizer):
    # F44: the mix already is what the model can do best.
    cup = (10.0, 10.0, 10.0, 10.0, 10.0)
    exact = optimizer.model.predict(fractions_of(cup))
    correction = optimizer.correction(exact, cup, exact)
    assert not correction.improves
    assert correction.additions_ml == (0.0,) * 5
    assert correction.expected_delta_e == correction.current_delta_e == pytest.approx(0.0)


def test_no_correction_when_the_cup_is_full(optimizer, settings):
    # F32, F44
    cup = (20.0, 20.0, 20.0, 0.0, settings.mixing.max_volume_ml - 60.0)
    correction = optimizer.correction(Lab.from_hex("#5f8fb5"), cup)
    assert not correction.improves and correction.total_ml == 0.0


# Sensor calibration ---------------------------------------------------------


def test_sensor_calibration(hw, settings):
    # F41
    calibrator = create_sensor_calibrator(settings)
    card = default_card()
    calibration = calibrate_sensor(hw, calibrator, card)
    assert calibration.n_patches == len(card.patches)
    assert calibration.residual_delta_e < 1.0
    assert len(calibration.dark) == len(calibration.white) == 10
    assert SensorCalibration.from_dict(calibration.to_dict()) == calibration

    hw.sensor.set_led(False)
    assert calibrator.normalise(measure(hw), calibration) == pytest.approx(np.zeros(10), abs=0.01)
    hw.sensor.set_led(True)
    assert calibrator.normalise(measure(hw), calibration) == pytest.approx(np.ones(10), abs=0.01)
    white = calibrator.to_lab(measure(hw), calibration)
    assert white.as_tuple() == pytest.approx((100.0, 0.0, 0.0), abs=1.0)

    with pytest.raises(ValueError):
        calibrator.calibrate(measure(hw), measure(hw), [])
    hw.sensor.set_led(False)
    dark = measure(hw)
    with pytest.raises(ValueError):
        calibrator.calibrate(dark, dark, [(dark, p.lab) for p in card.patches])


# Vision ---------------------------------------------------------------------


def test_camera_calibration_and_dominant_colours(hw, settings):
    # F11, F12
    vision = create_vision(settings)
    card = default_card()
    calibration = calibrate_camera(hw, vision, card)
    assert calibration.n_patches == 24 and calibration.card == card.name
    assert calibration.residual_delta_e < 3.0
    assert CameraCalibration.from_dict(calibration.to_dict()) == calibration

    colours = (Lab.from_hex("#c0392b"), Lab.from_hex("#2980b9"), Lab.from_hex("#f1c40f"))
    hw.world.scene = ObjectScene(tuple(zip(colours, (3.0, 2.0, 1.0), strict=True)), coverage=0.6)
    frame = hw.camera.capture()
    found = vision.dominant_colours(frame, calibration)

    assert settings.vision.min_colours <= len(found) <= settings.vision.max_colours
    assert sum(c.share for c in found) == pytest.approx(1.0, abs=0.05)
    assert [c.share for c in found] == sorted((c.share for c in found), reverse=True)
    for colour, share in zip(colours, (0.3, 0.2, 0.1), strict=True):
        best = min(found, key=lambda c: c.lab.delta_e(colour))
        assert best.lab.delta_e(colour) < 4.0
        assert best.share == pytest.approx(share, abs=0.03)

    # Without calibration the same pixels are further off: F11 is needed.
    raw = Lab.from_srgb8(frame[frame.shape[0] // 2, frame.shape[1] // 2 - frame.shape[1] // 6])
    assert raw.delta_e(colours[0]) > 4.0

    lab = vision.to_lab(frame, calibration)
    assert lab.shape == frame.shape

    # T04: the same reference colour again and again.
    repeats = [
        min(vision.dominant_colours(hw.camera.capture(), calibration),
            key=lambda c: c.lab.delta_e(colours[1])).lab
        for _ in range(5)
    ]  # fmt: skip
    assert max(a.delta_e(b) for a in repeats for b in repeats) < settings.camera.repeat_delta_e

    with pytest.raises(ValueError):
        vision.dominant_colours(frame.astype(float), calibration)
    with pytest.raises(ValueError):
        vision.calibrate(frame[:, :, 0], card)
