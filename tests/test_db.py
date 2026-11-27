from __future__ import annotations

import sqlite3
import threading
from datetime import UTC, datetime, timedelta

import pytest

from klex.api.db import (
    SCHEMA_VERSION,
    CalibrationKind,
    Database,
    DatabaseError,
    EventKind,
    RunMode,
)
from klex.color import DataPoint, Lab, SensorCalibration
from klex.control import EndReason
from klex.hal import PumpCalibration
from klex.vision import CameraCalibration

T0 = datetime(2026, 12, 1, 8, 30, tzinfo=UTC)


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "data" / "klex.sqlite3")
    yield database
    database.close()


def test_schema_version_and_reopen(tmp_path):
    path = tmp_path / "klex.sqlite3"
    first = Database(path)
    assert first.schema_version() == SCHEMA_VERSION >= 1
    first.log_event(EventKind.INFO, "Start")
    first.close()
    second = Database(path)
    assert second.schema_version() == SCHEMA_VERSION
    assert [e.message for e in second.list_events()] == ["Start"]
    second.close()


def test_newer_database_is_refused(tmp_path):
    path = tmp_path / "klex.sqlite3"
    Database(path).close()
    raw = sqlite3.connect(path)
    raw.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    raw.close()
    with pytest.raises(DatabaseError):
        Database(path)


def test_calibrations_round_trip(db):
    # F53: each kind, with its date.
    pump = PumpCalibration((1.04, 0.97, 1.06, 0.95, 1.02), (0.06, 0.05, 0.07, 0.05, 0.04))
    camera = CameraCalibration(
        "m", ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)), "c", 24, 0.8
    )
    sensor = SensorCalibration("m", (1.0,) * 10, (9.0,) * 10, ((0.5,) * 8,) * 3, 24, 0.2)

    assert db.latest_calibration(CalibrationKind.PUMP) is None
    db.save_calibration(CalibrationKind.PUMP, PumpCalibration((1.0,) * 5).to_dict(), at=T0)
    db.save_calibration(CalibrationKind.PUMP, pump.to_dict(), at=T0 + timedelta(days=1), note="neu")
    db.save_calibration(CalibrationKind.CAMERA, camera.to_dict(), at=T0)
    db.save_calibration(CalibrationKind.SENSOR, sensor.to_dict(), at=T0)

    record = db.latest_calibration(CalibrationKind.PUMP)
    assert PumpCalibration.from_dict(record.data) == pump
    assert record.created_at == T0 + timedelta(days=1)
    assert (record.kind, record.note) == (CalibrationKind.PUMP, "neu")
    stored_camera = db.latest_calibration(CalibrationKind.CAMERA)
    assert CameraCalibration.from_dict(stored_camera.data) == camera
    stored_sensor = db.latest_calibration(CalibrationKind.SENSOR)
    assert SensorCalibration.from_dict(stored_sensor.data) == sensor
    assert len(db.list_calibrations()) == 4
    assert [c.created_at for c in db.list_calibrations(CalibrationKind.PUMP)] == [
        T0 + timedelta(days=1),
        T0,
    ]
    with pytest.raises(ValueError):
        db.save_calibration("scale", {})


def test_data_points_round_trip(db):
    # F51: cumulative points of one cup share a series.
    first = DataPoint((5, 0, 0, 0, 20), Lab(80.0, -10.0, -12.0), tuple(i / 10 for i in range(10)))
    second = DataPoint((5, 3, 0, 0, 20), Lab(70.5, 4.25, -15.0))
    db.add_data_point(first, series="becher-1", at=T0, source="random")
    db.add_data_point(second, series="becher-1", at=T0 + timedelta(minutes=1))
    db.add_data_point(first, series="becher-2")

    records = db.list_data_points("becher-1")
    assert [r.point for r in records] == [first, second]
    assert records[0].created_at == T0 and records[0].source == "random"
    assert records[1].point.channels is None
    assert len(db.list_data_points()) == 3


def test_runs_and_rounds_round_trip(db):
    # F45
    target = Lab(62.0, -4.1, -35.4)
    run_id = db.start_run(RunMode.MIX, target, target_source="hex", at=T0)
    run = db.get_run(run_id)
    assert (run.target, run.mode, run.target_source) == (target, RunMode.MIX, "hex")
    assert run.started_at == T0
    assert run.finished_at is run.end_reason is run.recipe_ml is run.final_delta_e is None

    recipe = (24.1, 8.2, 0.0, 0.3, 17.4)
    db.set_run_recipe(run_id, recipe, expected_delta_e=1.15)
    db.add_round(run_id, 1, recipe, recipe, Lab(66.0, -3.0, -30.0), 6.2, at=T0)
    added = (2.0, 0.0, 0.0, 0.5, 0.0)
    cup = (26.1, 8.2, 0.0, 0.8, 17.4)
    db.add_round(
        run_id, 2, added, cup, Lab(62.5, -4.0, -34.0), 1.4,
        outcome=EndReason.REACHED, at=T0 + timedelta(minutes=2),
    )  # fmt: skip
    db.finish_run(run_id, EndReason.REACHED, final_delta_e=1.4, at=T0 + timedelta(minutes=2))

    run = db.get_run(run_id)
    assert run.recipe_ml == recipe and run.expected_delta_e == 1.15
    assert (run.end_reason, run.final_delta_e) == ("reached", 1.4)
    assert run.finished_at == T0 + timedelta(minutes=2)
    rounds = db.list_rounds(run_id)
    assert [r.number for r in rounds] == [1, 2]
    assert rounds[0].outcome is None and rounds[0].delta_e == 6.2
    assert (rounds[1].dosed_ml, rounds[1].cup_ml) == (added, cup)
    assert rounds[1].measured == Lab(62.5, -4.0, -34.0)
    assert rounds[1].outcome == EndReason.REACHED
    assert rounds[1].created_at == T0 + timedelta(minutes=2)


def test_aborted_round_and_selftest_series(db):
    # F61: the frozen state of an aborted run, without a measurement.
    first = db.start_run(RunMode.SELFTEST, Lab(50.0, 0.0, 0.0), series="selbsttest-1")
    second = db.start_run(RunMode.SELFTEST, Lab(60.0, 5.0, 5.0), series="selbsttest-1")
    db.start_run(RunMode.MIX, Lab(70.0, 0.0, 0.0))
    dosed = (3.0, 0.0, 0.0, 0.0, 0.0)
    db.add_round(second, 1, dosed, dosed, outcome=EndReason.EMERGENCY_STOP)
    db.finish_run(second, EndReason.EMERGENCY_STOP)

    aborted = db.list_rounds(second)[0]
    assert aborted.measured is None and aborted.delta_e is None
    assert aborted.outcome == "emergency_stop"
    assert [r.id for r in db.list_runs(series="selbsttest-1")] == [second, first]
    assert len(db.list_runs()) == 3
    assert len(db.list_runs(limit=1, offset=1)) == 1


def test_run_errors(db):
    with pytest.raises(DatabaseError):
        db.get_run(99)
    with pytest.raises(DatabaseError):
        db.finish_run(99, EndReason.FAULT)
    with pytest.raises(DatabaseError):
        db.add_round(99, 1, (0,) * 5, (0,) * 5)
    run_id = db.start_run(RunMode.MIX, Lab(50.0, 0.0, 0.0))
    db.add_round(run_id, 1, (1, 0, 0, 0, 0), (1, 0, 0, 0, 0))
    with pytest.raises(DatabaseError):
        db.add_round(run_id, 1, (1, 0, 0, 0, 0), (2, 0, 0, 0, 0))
    with pytest.raises(ValueError):
        db.add_round(run_id, 2, (1, 0, 0), (2, 0, 0, 0, 0))
    with pytest.raises(ValueError):
        db.start_run(RunMode.MIX, Lab(50.0, 0.0, 0.0), at=datetime(2026, 12, 1))


def test_event_log_round_trip(db):
    # F05, F61, F62, F63
    run_id = db.start_run(RunMode.MIX, Lab(50.0, 0.0, 0.0))
    db.log_event(EventKind.EMERGENCY_STOP, "Not-Aus betätigt", run_id=run_id, at=T0)
    db.log_event(
        EventKind.FAULT,
        "Farbsensor antwortet nicht",
        details={"component": "sensor", "kind": "missing"},
        at=T0 + timedelta(seconds=5),
    )
    db.log_event(EventKind.ABORT, "Abbruch durch Benutzer", run_id=run_id)
    db.log_event(EventKind.ACKNOWLEDGE, "Quittiert")

    events = db.list_events()
    assert [e.kind for e in events] == ["acknowledge", "abort", "fault", "emergency_stop"]
    fault = db.list_events(kind=EventKind.FAULT)[0]
    assert fault.details == {"component": "sensor", "kind": "missing"}
    assert fault.created_at == T0 + timedelta(seconds=5) and fault.run_id is None
    assert [e.message for e in db.list_events(run_id=run_id)] == [
        "Abbruch durch Benutzer",
        "Not-Aus betätigt",
    ]
    assert len(db.list_events(limit=2)) == 2


def test_database_is_usable_from_several_threads(db):
    def work(n: int) -> None:
        for i in range(25):
            db.log_event(EventKind.INFO, f"{n}-{i}")

    threads = [threading.Thread(target=work, args=(n,)) for n in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(db.list_events(limit=1000)) == 100


def test_in_memory_database():
    db = Database(":memory:")
    assert db.schema_version() == SCHEMA_VERSION
    db.close()
