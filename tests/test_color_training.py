"""Split, comparison, report and refit of the mixing model (F20, F24, T06)."""

from __future__ import annotations

import json

import pytest
from sim_mixing import OPTICS_MODES, trained

from klex.api.db import CalibrationKind, Database, RunMode
from klex.color import DataPoint, Lab, create_mixing_model, total_ml
from klex.color.absorption import AbsorptionModel
from klex.color.model import MODEL_FILE_NAME
from klex.color.neural import NeuralModel
from klex.color.training import (
    REPORT_NAME,
    SPLIT_BY_POINT,
    SPLIT_BY_SERIES,
    collect_points,
    collection_plan,
    compare_models,
    main,
    refit_model,
    split_points,
    write_report,
)
from klex.config import Settings
from klex.control.state import EndReason


def _points(n: int) -> list[DataPoint]:
    return [DataPoint((i + 1.0, 0, 0, 0, 10.0), Lab(50.0, 0.0, float(i))) for i in range(n)]


def test_split_keeps_the_points_of_a_cup_together():
    points = _points(50)
    series = [f"cup-{i // 5}" for i in range(50)]
    train, test, how = split_points(points, series, 0.8, seed=0)
    assert how == SPLIT_BY_SERIES
    assert len(train) == 40 and len(test) == 10
    cup_of = dict(zip([p.lab.b for p in points], series, strict=True))
    assert {cup_of[p.lab.b] for p in train}.isdisjoint({cup_of[p.lab.b] for p in test})
    # Same seed, same split; another seed, another split.
    assert split_points(points, series, 0.8, seed=0) == (train, test, how)
    assert split_points(points, series, 0.8, seed=1)[1] != test


def test_split_by_point_when_there_are_too_few_cups():
    points = _points(20)
    for series in (None, ["a"] * 10 + ["b"] * 10):
        train, test, how = split_points(points, series, 0.8, seed=0)
        assert how == SPLIT_BY_POINT
        assert len(train) == 16 and len(test) == 4
        assert sorted(p.lab.b for p in train + test) == [float(i) for i in range(20)]
    with pytest.raises(ValueError):
        split_points(points, None, 1.0, seed=0)
    with pytest.raises(ValueError):
        split_points(points, ["a"], 0.8, seed=0)
    with pytest.raises(ValueError):
        split_points(points[:1], None, 0.8, seed=0)


@pytest.mark.parametrize("optics", OPTICS_MODES)
def test_comparison_picks_the_variant_that_is_better_on_the_test_part(optics):
    # T06, F24
    comparison = trained(optics).comparison
    assert comparison.n_points == 50 and comparison.n_train == 40 and comparison.n_test == 10
    assert comparison.split == SPLIT_BY_SERIES
    assert {v.name for v in comparison.variants} == {AbsorptionModel.name, NeuralModel.name}
    best = min(comparison.variants, key=lambda v: v.test.mean_delta_e)
    assert comparison.chosen == best.name == trained(optics).model.name
    for variant in comparison.variants:
        assert variant.test.n_points == 10
        assert variant.test.max_delta_e >= variant.test.mean_delta_e > 0
    assert comparison.variant(AbsorptionModel.name).test.mean_delta_e < 1.0


def test_report_is_german_markdown_with_the_numbers_as_data(tmp_path):
    comparison = trained("shares").comparison
    markdown, data = write_report(comparison, tmp_path / "exports")
    text = markdown.read_text(encoding="utf-8")
    assert markdown.name == f"{REPORT_NAME}.md" and data.name == f"{REPORT_NAME}.json"
    assert "Lineares Absorptionsmodell" in text and "Neuronales Netz" in text
    assert "Im Betrieb verwendet: Lineares Absorptionsmodell" in text
    assert f"{comparison.variant('absorption').test.mean_delta_e:.2f}" in text
    assert chr(0x2014) not in text and "ß" not in text
    numbers = json.loads(data.read_text(encoding="utf-8"))
    assert numbers == json.loads(json.dumps(comparison.to_dict()))
    assert numbers["chosen"] == "absorption"
    assert numbers["variants"][0]["test"]["mean_delta_e"] > 0


def test_comparison_needs_enough_points(settings):
    with pytest.raises(ValueError):
        compare_models(trained("shares").points[:8], settings)


def _filled_database(run) -> Database:
    db = Database(":memory:")
    db.save_calibration(CalibrationKind.SENSOR, run.bench.sensor.to_dict())
    for point, series in zip(run.points, run.series, strict=True):
        db.add_data_point(point, series)
    return db


def _add_run(db: Database, run, finished: bool) -> int:
    """A mixing run with two measured rounds and one that was cut short."""
    target = Lab(60.0, 10.0, 10.0)
    run_id = db.start_run(RunMode.MIX, target)
    first = (2.0, 1.0, 3.0, 0.0, 44.0)
    second = (2.0, 1.0, 4.0, 0.5, 44.0)
    bench = run.bench
    db.add_round(run_id, 1, first, first, bench.true_colour(first), 4.0)
    db.add_round(run_id, 2, (0, 0, 1.0, 0.5, 0), second, bench.true_colour(second), 1.0)
    db.add_round(run_id, 3, (0, 0, 0, 0.2, 0), (2.0, 1.0, 4.0, 0.7, 44.0))
    if finished:
        db.finish_run(run_id, EndReason.EMERGENCY_STOP)
    return run_id


def test_rounds_of_finished_runs_become_data_points():
    run = trained("shares")
    db = _filled_database(run)
    finished = _add_run(db, run, finished=True)
    _add_run(db, run, finished=False)

    points, series = collect_points(db)
    assert len(points) == len(series) == 52
    assert series[:50] == run.series and series[50:] == [f"run-{finished}"] * 2
    # The round that was never measured and the run still going are left out.
    assert points[51].volumes_ml == (2.0, 1.0, 4.0, 0.5, 44.0) and points[51].channels is None
    assert len(collect_points(db, include_runs=False)[0]) == 50


def test_refit_makes_the_better_model_the_one_in_operation(tmp_path):
    # F24 and risk table 7.3: one call from the control layer.
    settings = Settings().with_overrides({"paths": {"data_dir": str(tmp_path)}})
    run = trained("path")
    db = _filled_database(run)
    _add_run(db, run, finished=True)
    assert not create_mixing_model(settings).fitted

    comparison, model = refit_model(db, settings)
    assert comparison.n_points == 52 and comparison.n_without_channels == 2
    assert comparison.chosen == model.name == AbsorptionModel.name
    in_operation = create_mixing_model(settings)
    assert in_operation.fitted and in_operation.name == comparison.chosen
    cup = (3.0, 1.0, 2.0, 0.0, 44.0)
    assert in_operation.predict_volumes(cup) == model.predict_volumes(cup)
    assert in_operation.predict_volumes(cup).delta_e(run.bench.true_colour(cup)) < 1.5
    assert (settings.paths.exports_dir / f"{REPORT_NAME}.md").is_file()
    assert (settings.paths.exports_dir / f"{REPORT_NAME}.json").is_file()

    with pytest.raises(ValueError):
        refit_model(Database(":memory:"), settings)


def test_training_command(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("KLEX_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("KLEX_CONFIG", raising=False)
    assert main([]) == 1
    assert "Keine Datenbank" in capsys.readouterr().out

    settings = Settings().with_overrides({"paths": {"data_dir": str(tmp_path)}})
    db = Database(settings.paths.database)
    assert main([]) == 1
    assert "Kein Modell erstellt" in capsys.readouterr().out

    run = trained("shares")
    db.save_calibration(CalibrationKind.SENSOR, run.bench.sensor.to_dict())
    for point, series in zip(run.points, run.series, strict=True):
        db.add_data_point(point, series)
    assert main(["--nur-datenpunkte"]) == 0
    output = capsys.readouterr().out
    assert "Vergleich der Mischmodelle" in output and "Modell gespeichert" in output
    assert (settings.paths.models_dir / MODEL_FILE_NAME).is_file()


def test_collection_plan_fits_the_cup_and_the_pumps(settings):
    plan = collection_plan(settings, cups=10, steps=5, seed=0)
    assert len(plan) == 10 and all(len(cup) == 5 for cup in plan)
    assert plan == collection_plan(settings, cups=10, steps=5, seed=0)
    seen_alone = set()
    totals = []
    for cup in plan:
        total = sum(total_ml(step) for step in cup)
        totals.append(total)
        assert total <= settings.mixing.max_volume_ml
        for step in cup:
            assert all(v == 0 or v >= settings.mixing.min_dose_ml for v in step)
        dyes = [i for i, v in enumerate(cup[0][:4]) if v > 0]
        if len(dyes) == 1:
            seen_alone.add(dyes[0])
    assert seen_alone == {0, 1, 2, 3}  # every dye once on its own in water
    assert max(totals) - min(totals) > 10.0  # cups filled to different levels
    assert any(step[4] > 0 and not any(step[:4]) for cup in plan for step in cup)  # water only
    with pytest.raises(ValueError):
        collection_plan(settings, cups=0)
