from __future__ import annotations

import itertools

import pytest
from controlkit import RECIPE, Rigs, ScriptedOptimizer

from klex.api.db import CalibrationKind, Database, RunMode
from klex.color import default_card, total_ml
from klex.control import Command, CommandError, EndReason, Mode, Prompt, State
from klex.control.demo import main as demo_main
from klex.hal import PumpCalibration
from klex.hal.sim import CardScene, ObjectScene


@pytest.fixture
def rigs():
    rigs = Rigs()
    yield rigs
    rigs.close()


# Data capture (F51, T15) ---------------------------------------------------------


def test_data_capture_stores_five_cumulative_points(rigs):
    rig = rigs.make()
    c = rig.controller
    c.start_data_capture(series="t15", seed=3)
    status = c.status()
    assert status.mode is Mode.DATA_CAPTURE and status.state is State.IDLE
    assert status.data_capture.series == "t15-b1"

    c.add_data_point((4.0, 0.0, 6.0, 0.0, 20.0))  # a given recipe
    rig.wait()
    for _ in range(4):  # random additions
        c.add_data_point()
        status = rig.wait()
        assert status.state is State.IDLE and status.mode is Mode.DATA_CAPTURE

    records = rig.db.list_data_points("t15-b1")
    assert len(records) == 5
    assert [r.source for r in records] == ["manual", "random", "random", "random", "random"]
    assert records[0].point.volumes_ml == pytest.approx((4.0, 0.0, 6.0, 0.0, 20.0), abs=1e-6)
    # Cumulative: every point holds the whole cup, and the cup only grows.
    totals = [total_ml(r.point.volumes_ml) for r in records]
    assert totals == sorted(totals) and len(set(totals)) == 5
    for earlier, later in itertools.pairwise(records):
        assert all(
            b >= a for a, b in zip(earlier.point.volumes_ml, later.point.volumes_ml, strict=True)
        )
    assert records[-1].point.volumes_ml == status.cup_ml
    assert status.cup_ml == pytest.approx(rig.hw.world.cup_volumes(), abs=0.5)
    # Measured after every addition, stirred, with the sensor channels for F24.
    assert all(len(r.point.channels) == 10 for r in records)
    assert len({r.point.lab for r in records}) == 5
    assert rig.hw.world.unmixed_share() < 0.01
    assert status.data_capture.points_in_cup == 5
    assert rig.db.list_runs() == []  # data points are not mixing runs


def test_data_capture_stops_at_the_volume_limit_and_asks_for_a_cup_change(rigs):
    rig = rigs.make()
    c = rig.controller
    limit = rig.settings.mixing.max_volume_ml
    c.start_data_capture(series="voll", seed=1)
    with pytest.raises(CommandError):
        c.add_data_point((0.0, 0.0, 0.0, 0.0, limit + 1.0))
    with pytest.raises(CommandError):
        c.add_data_point((1.0, 2.0))

    status = c.status()
    while status.prompt is None:
        c.add_data_point()
        status = rig.wait()
        assert total_ml(status.cup_ml) <= limit + 1e-6
        assert status.data_capture.points_in_cup < 20
    assert status.prompt is Prompt.CUP_CHANGE
    assert status.data_capture.points_in_cup >= 5
    assert rig.hw.world.total_volume() <= limit * (1 + rig.settings.dosing.tolerance)
    assert not status.allows(Command.ADD_DATA_POINT)
    with pytest.raises(CommandError):
        c.add_data_point()
    in_first_cup = status.data_capture.points_in_cup

    rig.hw.world.empty_cup()
    c.confirm_cup_change()
    status = c.status()
    assert status.prompt is None and total_ml(status.cup_ml) == 0.0
    assert status.data_capture.series == "voll-b2"
    c.add_data_point()
    rig.wait()
    assert len(rig.db.list_data_points("voll-b1")) == in_first_cup
    assert len(rig.db.list_data_points("voll-b2")) == 1

    c.end_session()
    status = c.status()
    assert status.mode is Mode.NONE and status.state is State.IDLE and status.data_capture is None


# Self-test (F52, T15) ------------------------------------------------------------


def test_selftest_runs_three_reachable_card_patches(rigs):
    card = default_card()
    light = {p.name for p in card.patches if p.lab.L > 60}
    optimizer = ScriptedOptimizer(reachable=lambda lab: lab.L > 60)
    rig = rigs.make(optimizer=optimizer)
    c, world = rig.controller, rig.hw.world

    c.start_selftest()
    status = rig.wait()
    assert status.mode is Mode.SELFTEST and status.prompt is Prompt.CUP_CHANGE
    assert len(status.selftest.patches) == rig.settings.selftest.targets_per_run == 3
    assert set(status.selftest.patches) <= light  # only reachable patches are targets
    assert world.total_volume() == 0.0  # waits for the cup before the first target

    for done in range(1, 4):
        assert c.status().allows(Command.CONFIRM_CUP_CHANGE)
        world.empty_cup()
        c.confirm_cup_change()
        status = rig.wait()
        assert status.state is State.DONE
        assert len(status.selftest.results) == done
        assert world.total_volume() == pytest.approx(total_ml(RECIPE), rel=0.05)
        if done < 3:
            # No next target before the cup change is confirmed.
            assert status.prompt is Prompt.CUP_CHANGE and not status.selftest.finished
            rig.hw.clock.advance(60.0)
            assert world.total_volume() == pytest.approx(total_ml(RECIPE), rel=0.05)
            assert not status.allows(Command.RESET)

    assert status.selftest.finished and status.prompt is None
    assert status.allowed_commands == (Command.RESET,)
    for result, name in zip(status.selftest.results, status.selftest.patches, strict=True):
        assert result.patch == name and result.end_reason is EndReason.NO_IMPROVEMENT
        assert result.rounds == 1 and len(result.delta_e_per_round) == 1
        assert result.final_delta_e == result.delta_e_per_round[0]

    runs = rig.db.list_runs(series=status.selftest.series)
    assert len(runs) == 3 and all(r.mode is RunMode.SELFTEST for r in runs)
    assert {r.target_source for r in runs} == {f"card:{n}" for n in status.selftest.patches}
    assert all(len(rig.db.list_rounds(r.id)) == 1 for r in runs)

    c.reset()
    assert c.status().mode is Mode.NONE and c.status().selftest is None


def test_selftest_without_reachable_patches_does_not_start(rigs):
    rig = rigs.make(optimizer=ScriptedOptimizer(reachable=False))
    rig.controller.start_selftest()
    status = rig.wait()
    assert status.mode is Mode.NONE and status.state is State.IDLE
    assert "erreichbar" in status.message


def test_selftest_can_be_given_up_between_two_targets(rigs):
    rig = rigs.make()
    c = rig.controller
    c.start_selftest(2)
    rig.wait()
    c.confirm_cup_change()
    assert rig.wait().state is State.DONE
    c.abort()
    status = c.status()
    assert status.state is State.IDLE and status.mode is Mode.NONE


# Calibration (F53) -------------------------------------------------------------


def test_pump_calibration_gives_flow_rate_and_afterflow(rigs):
    rig = rigs.make(calibrated=False)
    c, world = rig.controller, rig.hw.world
    channel = 2
    nominal = PumpCalibration.nominal(rig.settings)
    assert c.status().calibrated.pump is None

    with pytest.raises(CommandError):
        c.start_pump_calibration(7)
    c.start_pump_calibration(channel)
    status = c.status()
    assert status.mode is Mode.CALIBRATE_PUMP and status.prompt is Prompt.MEASURING_CUP
    assert status.calibration.suggested_run_s == rig.settings.dosing.calibration_run_s
    assert not status.allows(Command.SAVE_CALIBRATION)

    for run in range(4):
        world.empty_cup()
        c.run_pump_calibration()
        status = rig.wait()
        assert status.prompt is Prompt.ENTER_AMOUNT and status.state is State.IDLE
        assert status.allowed_commands == (Command.END_SESSION, Command.ENTER_PUMP_AMOUNT)
        measured = world.cup_volumes()
        assert measured[channel] > 0 and total_ml(measured) == measured[channel]  # only this pump
        with pytest.raises(CommandError):
            c.enter_pump_amount(0.0)
        c.enter_pump_amount(measured[channel])
        status = c.status()
        assert len(status.calibration.runs) == run + 1 and status.calibration.can_save
    seconds = {s for s, _ in status.calibration.runs}
    assert seconds == {
        rig.settings.dosing.calibration_run_s,
        rig.settings.dosing.calibration_short_run_s,
    }
    # Two run times separate the two: both are close to the truth of the device.
    assert status.calibration.flow_ml_per_s == pytest.approx(
        world.true_flow_ml_per_s[channel], rel=0.02
    )
    assert status.calibration.afterflow_ml == pytest.approx(
        world.config.afterflow_ml[channel], abs=0.1
    )

    c.save_calibration()
    status = c.status()
    assert status.mode is Mode.NONE and status.calibrated.pump is not None
    record = rig.db.latest_calibration(CalibrationKind.PUMP)
    stored = PumpCalibration.from_dict(record.data)
    assert record.created_at == status.calibrated.pump
    assert stored.flow_ml_per_s[channel] != nominal.flow_ml_per_s[channel]
    # The other channels keep what they had.
    assert stored.flow_ml_per_s[0] == nominal.flow_ml_per_s[0]


def test_pump_calibration_run_can_be_aborted(rigs):
    rig = rigs.make(calibrated=False)
    c = rig.controller
    c.start_pump_calibration(0)
    rig.on_state(State.DOSE, lambda: rig.hw.clock.call_later(3.0, c.abort))
    c.run_pump_calibration()
    status = rig.wait()
    assert status.state is State.ABORT and status.end_reason is EndReason.USER_ABORT
    assert rig.hw.world.pump_flowing() is None
    assert rig.hw.world.total_volume() < 5.0
    assert rig.db.latest_calibration(CalibrationKind.PUMP) is None


def test_camera_calibration_with_retry_after_a_bad_frame(rigs):
    rig = rigs.make(calibrated=False)
    c, world = rig.controller, rig.hw.world
    assert not c.status().allows(Command.CAPTURE)
    c.start_camera_calibration()
    assert c.status().prompt is Prompt.PLACE_CARD

    # The card was forgotten: a message, no fault, and another try is possible.
    world.scene = ObjectScene()
    c.capture_camera_calibration()
    status = rig.wait()
    assert status.state is State.IDLE and status.mode is Mode.CALIBRATE_CAMERA
    assert "nicht auswertbar" in status.message and not status.calibration.can_save

    world.scene = CardScene(default_card())
    c.capture_camera_calibration()
    status = rig.wait()
    assert status.message is None and status.calibration.can_save
    assert status.calibration.residual_delta_e < 3.0
    c.save_calibration()
    status = c.status()
    assert status.calibrated.camera is not None and status.allows(Command.CAPTURE)
    assert rig.db.latest_calibration(CalibrationKind.CAMERA) is not None


def test_sensor_calibration_dark_white_patches(rigs):
    rig = rigs.make(calibrated=False)
    c, world = rig.controller, rig.hw.world
    card = default_card()
    assert not c.status().allows(Command.START_DATA_CAPTURE)

    c.start_sensor_calibration()
    status = c.status()
    assert status.prompt is Prompt.SENSOR_DARK and status.calibration.next_step == "dark"
    with pytest.raises(CommandError):
        c.measure_sensor_step(patch=3)  # dark and white come first
    c.measure_sensor_step()
    status = rig.wait()
    assert status.prompt is Prompt.SENSOR_WHITE
    c.measure_sensor_step()
    status = rig.wait()
    assert status.prompt is Prompt.SENSOR_PATCH and status.calibration.next_patch == 0
    assert status.calibration.next_patch_name == card.patches[0].name
    assert not status.allows(Command.SAVE_CALIBRATION)
    assert State.MEASURE in rig.states and not rig.hw.sensor.led_is_on()

    for index, patch in enumerate(card.patches):
        assert c.status().calibration.next_patch == index
        world.place_under_sensor(patch.lab)
        c.measure_sensor_step()
        rig.wait()
    world.place_under_sensor(None)
    status = c.status()
    assert status.calibration.patches_measured == tuple(range(24))
    assert not status.allows(Command.MEASURE_SENSOR_STEP)

    c.save_calibration()
    status = c.status()
    assert status.mode is Mode.NONE and status.calibrated.sensor is not None
    record = rig.db.latest_calibration(CalibrationKind.SENSOR)
    assert record.data["n_patches"] == 24 and record.data["residual_delta_e"] < 1.0
    assert status.allows(Command.START_DATA_CAPTURE)


def test_calibrations_are_loaded_at_start(rigs):
    db = Database(":memory:")
    first = rigs.make(db=db)
    dates = first.controller.status().calibrated
    assert None not in (dates.pump, dates.camera, dates.sensor)
    second = rigs.make(db=db, calibrated=False)
    assert second.controller.status().calibrated == dates
    stored = PumpCalibration.from_dict(db.latest_calibration(CalibrationKind.PUMP).data)
    assert second.controller._pump_cal == stored


def test_end_session_discards_an_open_calibration(rigs):
    rig = rigs.make(calibrated=False)
    c = rig.controller
    c.start_sensor_calibration()
    c.measure_sensor_step()
    rig.wait()
    c.end_session()
    assert c.status().mode is Mode.NONE and c.status().calibration is None
    assert rig.db.latest_calibration(CalibrationKind.SENSOR) is None


# Demo --------------------------------------------------------------------------


def test_demo_runs_a_complete_mixing_run(capsys):
    assert demo_main(["demo"]) == 0
    out = capsys.readouterr().out
    for state in ("Rezept", "Dosieren", "Rühren", "Messen", "Bewerten", "Fertig"):
        assert f"[{state}]" in out
    assert "Durchgang 1/6" in out and "Ende:" in out
