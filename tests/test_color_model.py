"""Sensor calibration and both mixing model variants (F20, F24, F41, T05, T06)."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest
from sim_mixing import OPTICS_MODES, make_bench, trained

from klex.color import DataPoint, Lab, create_mixing_model, default_card, evaluate_model
from klex.color.absorption import BOTH, PATH, SHARES, AbsorptionModel
from klex.color.model import MODEL_FILE_NAME, load_model
from klex.color.neural import NeuralModel
from klex.color.spectral import METHOD, SpectralSensorCalibrator, ideal_xyz_matrix
from klex.color.training import collection_plan
from klex.config import Settings
from klex.hal.sim.bench import measure, measure_lab

# Sensor calibration ----------------------------------------------------------


@pytest.mark.parametrize("optics", OPTICS_MODES)
def test_sensor_measures_liquids_on_the_scale_of_the_card(optics):
    # F41: calibrated on card patches, used on liquids. The true colour of a
    # mix is what the camera scale would say.
    bench = make_bench(optics)
    assert bench.sensor.method == METHOD
    assert bench.sensor.residual_delta_e < 0.5
    rng = np.random.default_rng(5)
    errors = []
    for _ in range(25):
        bench.hw.world.empty_cup()
        volumes = rng.dirichlet(np.full(5, 0.6)) * rng.uniform(30.0, 100.0)
        bench.hw.world.fill_cup(volumes)
        measured = measure_lab(bench.hw, bench.calibrator, bench.sensor)
        errors.append(measured.delta_e(bench.true_colour(volumes)))
    assert np.mean(errors) < 0.5
    assert np.max(errors) < 1.5


def test_repeated_measurements_scatter_little(settings):
    # T05: the same mix ten times.
    bench = make_bench()
    bench.hw.world.fill_cup((6.0, 2.0, 4.0, 1.0, 37.0))
    repeats = [measure_lab(bench.hw, bench.calibrator, bench.sensor) for _ in range(10)]
    assert max(a.delta_e(b) for a in repeats for b in repeats) < settings.sensor.repeat_delta_e


def test_sensor_calibration_works_with_few_patches_and_checks_its_input(settings):
    bench = make_bench()
    hw, calibrator = bench.hw, SpectralSensorCalibrator(settings)
    hw.sensor.set_led(False)
    dark = measure(hw)
    hw.sensor.set_led(True)
    white = measure(hw)
    patches = []
    for patch in default_card().patches[:4]:
        hw.world.place_under_sensor(patch.lab)
        patches.append((measure(hw), patch.lab))
    hw.world.place_under_sensor(None)
    # Four patches cannot determine 24 numbers: the fit stays near the ideal
    # sensor instead of failing or inventing a wild matrix.
    few = calibrator.calibrate(dark, white, patches)
    assert few.n_patches == 4 and few.residual_delta_e < 2.0
    assert np.abs(few.matrix_array() - ideal_xyz_matrix()).max() < 0.2
    assert calibrator.to_lab(white, few).as_tuple() == pytest.approx((100, 0, 0), abs=1.5)

    with pytest.raises(ValueError):
        calibrator.calibrate(dark, white, patches[:2])
    with pytest.raises(ValueError):
        calibrator.calibrate(white, dark, patches)
    foreign = dataclasses.replace(few, method="placeholder-spectral-xyz")
    with pytest.raises(ValueError):
        calibrator.to_lab(white, foreign)


# Absorption model ------------------------------------------------------------


@pytest.mark.parametrize("optics", OPTICS_MODES)
def test_model_from_fifty_cumulative_points_predicts_fresh_mixes(optics):
    # F20, T06 and the done criterion of S3: about 50 points, collected
    # cumulatively as in F51, then mixes the model has never seen.
    run = trained(optics)
    assert len(run.points) == 50
    fresh, _ = run.bench.collect(collection_plan(run.bench.settings, cups=5, steps=4, seed=99))
    report = evaluate_model(run.model, fresh)
    assert report.n_points == 20
    assert report.mean_delta_e < 1.0
    assert report.max_delta_e < 2.5


@pytest.mark.parametrize("optics", OPTICS_MODES)
def test_the_fit_finds_the_optical_behaviour_of_the_cup(optics):
    run = trained(optics)
    model = AbsorptionModel(run.bench.settings)
    model.fit(run.points, run.bench.sensor)
    assert model.fitted
    assert model.behaviour in ({SHARES} if optics == "shares" else {PATH, BOTH})

    cup = np.array([4.0, 2.0, 3.0, 0.5, 40.5])
    with_water = cup + np.array([0, 0, 0, 0, 40.0])
    lighter_by = model.predict_volumes(with_water).L - model.predict_volumes(cup).L
    if optics == "shares":
        assert lighter_by > 3.0  # water lightens
    else:
        assert abs(lighter_by) < 1.0  # water only makes the cup deeper
    # More dye darkens in both.
    assert model.predict_volumes(cup + np.array([0, 0, 0, 3.0, 0])).L < model.predict_volumes(cup).L


def test_equally_full_cups_are_read_as_shares():
    # Nothing in such data tells the behaviours apart; F20 speaks of shares.
    bench = make_bench("path")
    rng = np.random.default_rng(3)
    points = []
    for _ in range(20):
        bench.hw.world.empty_cup()
        bench.hw.world.fill_cup(rng.dirichlet(np.full(5, 0.6)) * 50.0)
        points.append(bench.measure_point(bench.hw.world.cup_volumes()))
    model = AbsorptionModel(bench.settings)
    assert model.fit(points).mean_delta_e < 0.5
    assert model.behaviour == SHARES


def test_predictions_by_volume_and_by_share_agree(settings):
    model = trained("path").model
    fractions = np.array([0.1, 0.05, 0.2, 0.01, 0.64])
    volumes = fractions * settings.mixing.first_mix_ml
    # ``predict(fractions)`` answers for a cup at the first mix volume.
    assert model.predict(fractions) == model.predict_volumes(volumes)
    many = model.predict_volumes_many(np.array([volumes, 2 * volumes]))
    assert many.shape == (2, 3)
    assert many[0] == pytest.approx(model.predict_volumes(volumes).as_tuple())
    assert many[1, 0] < many[0, 0]  # light path: twice the dye is darker
    assert model.predict_many(fractions[None])[0] == pytest.approx(many[0])
    # An empty cup shows the white ground.
    assert model.predict_volumes(np.zeros(5)).as_tuple() == pytest.approx((100, 0, 0), abs=1.5)


def test_points_without_channels_still_improve_the_model():
    # Rounds of finished runs are stored with their colour only. Half of the
    # training points lose their channel values here.
    run = trained("shares")
    stripped = [DataPoint(p.volumes_ml, p.lab) if i % 2 else p for i, p in enumerate(run.points)]
    fresh, _ = run.bench.collect(collection_plan(run.bench.settings, cups=4, steps=4, seed=98))

    mixed = AbsorptionModel(run.bench.settings)
    mixed.fit(stripped)
    assert evaluate_model(mixed, fresh).mean_delta_e < 1.0

    colour_only = AbsorptionModel(run.bench.settings)
    before = evaluate_model(colour_only, fresh).mean_delta_e
    colour_only.fit([DataPoint(p.volumes_ml, p.lab) for p in run.points])
    assert evaluate_model(colour_only, fresh).mean_delta_e < min(2.0, before)


def test_absorption_model_checks_its_input(settings):
    model = AbsorptionModel(settings)
    assert not model.fitted and model.behaviour == SHARES
    points = trained("shares").points
    with pytest.raises(ValueError):
        model.fit(points[:3])
    foreign = dataclasses.replace(trained("shares").bench.sensor, method="something-else")
    with pytest.raises(ValueError):
        model.fit(points, foreign)
    with pytest.raises(ValueError):
        AbsorptionModel(settings, shares=np.zeros((4, 8)))
    with pytest.raises(ValueError):
        evaluate_model(model, [])


# Neural net ------------------------------------------------------------------


@pytest.mark.parametrize("optics", OPTICS_MODES)
def test_neural_model_learns_from_the_same_points(optics):
    # F24: small, so no match for the absorption model on 50 points, but it
    # has to be a usable model of the cup.
    run = trained(optics)
    model = NeuralModel(run.bench.settings)
    report = model.fit(run.points)
    assert report.n_points == 50 and report.mean_delta_e < 1.0
    fresh, _ = run.bench.collect(collection_plan(run.bench.settings, cups=5, steps=4, seed=97))
    assert evaluate_model(model, fresh).mean_delta_e < 5.0
    # Trained twice, the same net.
    again = NeuralModel(run.bench.settings)
    again.fit(run.points)
    cup = (3.0, 1.0, 2.0, 0.0, 44.0)
    assert again.predict_volumes(cup) == model.predict_volumes(cup)
    assert 0.0 <= model.predict_volumes((0, 0, 0, 100.0, 0)).L <= 100.0


def test_unfitted_neural_model_refuses_to_predict(settings):
    model = NeuralModel(settings)
    assert not model.fitted
    with pytest.raises(ValueError):
        model.predict((0.2, 0.2, 0.2, 0.2, 0.2))
    with pytest.raises(ValueError):
        model.fit(trained("shares").points[:3])


# Storage ---------------------------------------------------------------------


@pytest.mark.parametrize("variant", [AbsorptionModel, NeuralModel])
def test_models_survive_save_and_load(variant, tmp_path):
    run = trained("path")
    model = variant(run.bench.settings)
    model.fit(run.points)
    file = tmp_path / "models" / "model.json"
    model.save(file)

    loaded = load_model(file)
    assert type(loaded) is variant and loaded.name == model.name and loaded.fitted
    cups = np.array([p.volumes_ml for p in run.points[:10]])
    assert np.array_equal(loaded.predict_volumes_many(cups), model.predict_volumes_many(cups))

    other = NeuralModel if variant is AbsorptionModel else AbsorptionModel
    with pytest.raises(ValueError):
        other.load(file)


def test_operation_uses_the_saved_model_of_either_variant(tmp_path):
    settings = Settings().with_overrides({"paths": {"data_dir": str(tmp_path)}})
    guessed = create_mixing_model(settings)
    assert isinstance(guessed, AbsorptionModel) and not guessed.fitted

    run = trained("shares")
    neural = NeuralModel(settings)
    neural.fit(run.points)
    neural.save(settings.paths.models_dir / MODEL_FILE_NAME)
    in_operation = create_mixing_model(settings)
    cup = (3.0, 1.0, 2.0, 0.0, 44.0)
    assert isinstance(in_operation, NeuralModel)
    assert in_operation.predict_volumes(cup) == neural.predict_volumes(cup)

    (settings.paths.models_dir / MODEL_FILE_NAME).write_text('{"model": "unknown"}')
    with pytest.raises(ValueError):
        create_mixing_model(settings)


def test_guessed_model_is_neutral_where_it_must_be(settings):
    model = AbsorptionModel(settings)
    assert model.predict_volumes((0, 0, 0, 0, 50.0)) == Lab(100.0, 0.0, 0.0) or (
        model.predict_volumes((0, 0, 0, 0, 50.0)).as_tuple() == pytest.approx((100, 0, 0), abs=0.1)
    )
    grey = model.predict_volumes((0, 0, 0, 10.0, 40.0))
    assert grey.L < 80 and abs(grey.a) < 1 and abs(grey.b) < 1
