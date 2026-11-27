"""Recipe and correction optimizer on a trained model (F21 to F23, F43, F44, F46, T07, T08)."""

from __future__ import annotations

import numpy as np
import pytest
from sim_mixing import OPTICS_MODES, mix, reachable_targets, trained

from klex.color import Lab, add_volumes, create_optimizer, total_ml
from klex.color.recipe import ModelOptimizer

# A limit far below the one of the Pflichtenheft (5). With it the first mix,
# which is deliberately too light (F23), never passes and the corrections
# have to do the work.
STRICT_LIMIT = 1.5


@pytest.fixture(params=OPTICS_MODES)
def run(request):
    return trained(request.param)


@pytest.fixture
def optimizer(run):
    return create_optimizer(run.model, run.bench.settings)


def test_first_recipe_on_a_trained_model(run, optimizer, settings):
    # F21, F22, F23, F32
    mixing = settings.mixing
    for target in reachable_targets(run.bench, 6, seed=11):
        recipe = optimizer.first_recipe(target)
        assert all(v == 0 or v >= mixing.min_dose_ml for v in recipe.volumes_ml)
        assert recipe.total_ml == pytest.approx(mixing.first_mix_ml)
        assert recipe.aimed_at == target.lighter(mixing.lightness_offset)
        assert recipe.predicted == run.model.predict_volumes(recipe.volumes_ml)
        assert recipe.first_mix_delta_e == pytest.approx(recipe.predicted.delta_e(recipe.aimed_at))
        assert recipe.delta_e_to_target == pytest.approx(recipe.predicted.delta_e(target))
        # The target is a real mix: within reach, and the model knows it.
        assert recipe.reachable and recipe.expected_delta_e < 1.0
        # The first mix is lighter than the target, not on it. (A target
        # that is nearly white already cannot be lightened by much.)
        # Nor is there a colour at L = 100 other than white to aim at.
        if target.L < 90:
            assert recipe.first_mix_delta_e < 1.0
            assert target.L + 0.5 * mixing.lightness_offset < recipe.predicted.L
        assert recipe.delta_e_to_target > recipe.expected_delta_e
        assert optimizer.first_recipe(target) == recipe


@pytest.mark.parametrize("hex_colour", ["#ff0000", "#00ff00", "#0000ff"])
def test_colours_outside_the_gamut_are_flagged_before_the_start(run, optimizer, hex_colour):
    # F22, T08: no mix of these liquids gives a saturated screen colour.
    recipe = optimizer.first_recipe(Lab.from_hex(hex_colour))
    assert recipe.expected_delta_e > run.bench.settings.mixing.unreachable_delta_e
    assert not recipe.reachable
    assert recipe.total_ml == pytest.approx(run.bench.settings.mixing.first_mix_ml)
    assert not mix(run.bench, optimizer, Lab.from_hex(hex_colour)).started


def test_reachability_does_not_depend_on_the_lightening(run):
    # Decision of the conductor: the expected deviation is the best the model
    # can do for the real target. However far the first mix is lightened, a
    # colour within the gamut stays reachable.
    settings = run.bench.settings.with_overrides({"mixing": {"lightness_offset": 30.0}})
    target = run.bench.true_colour((10.0, 6.0, 8.0, 4.0, 22.0))
    assert target.L < 70
    recipe = ModelOptimizer(run.model, settings).first_recipe(target)
    assert pytest.approx(min(100.0, target.L + 30.0)) == recipe.aimed_at.L
    assert recipe.delta_e_to_target > settings.mixing.unreachable_delta_e
    assert recipe.reachable and recipe.expected_delta_e < 1.0


def test_corrections_never_remove_and_never_overfill(run, optimizer, settings):
    # F32, F43: for any cup and any target.
    mixing = settings.mixing
    rng = np.random.default_rng(4)
    improved = 0
    for target in reachable_targets(run.bench, 12, seed=21):
        cup = rng.dirichlet(np.full(5, 0.5)) * rng.uniform(20.0, 99.5)
        measured = run.bench.true_colour(cup)
        correction = optimizer.correction(target, cup, measured)
        assert all(v == 0 or v >= mixing.min_dose_ml for v in correction.additions_ml)
        assert total_ml(cup) + correction.total_ml <= mixing.max_volume_ml + 1e-9
        assert correction.current_delta_e == pytest.approx(measured.delta_e(target))
        if correction.improves:
            improved += 1
            assert correction.total_ml >= mixing.min_dose_ml
            assert (
                correction.expected_delta_e
                <= correction.current_delta_e - mixing.min_improvement_delta_e
            )
        else:
            assert correction.additions_ml == (0.0,) * 5
            assert correction.expected_delta_e == correction.current_delta_e
        assert optimizer.correction(target, cup, measured) == correction
    assert improved >= 6


def test_correction_prefers_the_smaller_of_two_equal_additions(run, optimizer):
    # A mix that only lacks a little black must not be topped up with water.
    cup = (3.0, 2.0, 4.0, 0.5, 40.5)
    wanted = add_volumes(cup, (0, 0, 0, 1.0, 0))
    target = run.model.predict_volumes(wanted)
    correction = optimizer.correction(target, cup, run.model.predict_volumes(cup))
    assert correction.improves and correction.expected_delta_e < 0.3
    assert correction.additions_ml[3] == pytest.approx(1.0, abs=0.3)
    assert correction.total_ml < 2.0


def test_no_correction_when_only_taking_out_would_help(run, optimizer, settings):
    # F44: the cup is too dark and too full to be thinned, or already right.
    dark = (10.0, 10.0, 10.0, 30.0, 39.75)
    pale = run.model.predict_volumes((0.5, 0.0, 0.5, 0.0, 49.0))
    stuck = optimizer.correction(pale, dark, run.model.predict_volumes(dark))
    assert not stuck.improves and stuck.total_ml == 0.0

    cup = (5.0, 5.0, 5.0, 1.0, 34.0)
    exact = run.model.predict_volumes(cup)
    done = optimizer.correction(exact, cup, exact)
    assert not done.improves and done.expected_delta_e == pytest.approx(0.0)

    full = (20.0, 20.0, 20.0, 0.0, settings.mixing.max_volume_ml - 60.0)
    assert not optimizer.correction(pale, full).improves


def test_water_is_not_wasted_where_it_cannot_lighten():
    # Light path: water makes the cup deeper and nothing else. A model that
    # only knew shares would keep adding it.
    run = trained("path")
    optimizer = create_optimizer(run.model, run.bench.settings)
    cup = (4.0, 3.0, 3.0, 0.5, 39.5)
    lighter = run.model.predict_volumes((2.0, 1.5, 1.5, 0.2, 44.8))
    correction = optimizer.correction(lighter, cup, run.model.predict_volumes(cup))
    assert not correction.improves


def test_correction_accounts_for_the_gap_between_model_and_measurement(run, optimizer):
    cup = (3.0, 2.0, 4.0, 0.5, 40.5)
    modelled = run.model.predict_volumes(cup)
    target = Lab(modelled.L - 6.0, modelled.a, modelled.b)
    plain = optimizer.correction(target, cup)
    assert plain.current_delta_e == pytest.approx(modelled.delta_e(target))
    # The sensor says the cup is already darker than the model thinks: less
    # has to be added.
    darker = Lab(modelled.L - 4.0, modelled.a, modelled.b)
    informed = optimizer.correction(target, cup, darker)
    assert informed.current_delta_e == pytest.approx(darker.delta_e(target))
    assert plain.improves and informed.improves
    assert informed.additions_ml[3] < plain.additions_ml[3]


def test_targets_are_reached_within_six_rounds(run, optimizer, settings):
    # F46, T07 and the done criterion of S3, on the simulated device with its
    # pump errors, afterflow and sensor noise.
    mixing = settings.mixing
    targets = reachable_targets(run.bench, 8, seed=7)
    for limit in (mixing.delta_e_limit, STRICT_LIMIT):
        results = [mix(run.bench, optimizer, target, limit) for target in targets]
        for result in results:
            assert result.started
            assert total_ml(result.cup_ml) <= mixing.max_volume_ml
            assert run.bench.hw.world.total_volume() <= mixing.max_volume_ml + 1.0
            assert all(v >= 0 for addition in result.additions for v in addition)
            assert result.rounds <= mixing.max_rounds
        assert sum(r.reached for r in results) == len(targets)
    # With the strict limit the corrections did the work, and quickly.
    assert any(r.rounds > 1 for r in results)
    assert np.mean([r.rounds for r in results]) <= 3.0
    assert np.mean([r.final_delta_e for r in results]) < 1.0


def test_corrections_recover_from_a_poor_model(settings):
    # Before any model is trained the device runs on guessed coefficients.
    # The gap between prediction and measurement has to carry the corrections.
    from klex.color.absorption import AbsorptionModel

    bench = trained("shares").bench
    optimizer = create_optimizer(AbsorptionModel(settings), settings)
    results = [mix(bench, optimizer, t) for t in reachable_targets(bench, 6, seed=7)]
    started = [r for r in results if r.started]
    assert len(started) >= 5
    for result in started:
        assert total_ml(result.cup_ml) <= settings.mixing.max_volume_ml
        assert result.final_delta_e <= result.delta_e[0] + 1e-9
    assert sum(r.reached for r in started) >= len(started) - 1
