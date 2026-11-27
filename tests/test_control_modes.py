from __future__ import annotations

import itertools
import json
import re

import numpy as np
import pytest
from controlkit import FAR_TARGET, RECIPE, Rigs, ScriptedOptimizer

from klex.api.db import CalibrationKind, Database, EventKind, RunMode
from klex.color import Lab, default_card, total_ml
from klex.color.training import collection_plan
from klex.config import ConfigError, Settings
from klex.control import (
    END_REASON_TEXT,
    PROMPT_TEXT,
    Command,
    CommandError,
    EndReason,
    Mode,
    Prompt,
    State,
)
from klex.control.demo import main as demo_main
from klex.control.texts import COMMAND_TEXT, calibration_problem, card_problem, model_fitted
from klex.hal import PumpCalibration
from klex.hal.sim import CardScene, ObjectScene
from klex.vision.calibration import REASONS, CalibrationError


@pytest.fixture
def rigs():
    rigs = Rigs()
    yield rigs
    rigs.close()


# Data capture (F51, T15) ---------------------------------------------------------


def test_data_capture_stores_five_cumulative_points(rigs):
    rig = rigs.make()
    c = rig.controller
    c.start_data_capture(series="t15", seed=3, random=True)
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
    c.start_data_capture(series="voll", seed=1, random=True)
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


def test_data_capture_follows_the_collection_plan_by_default(rigs):
    # F51: the plan of the model training, with different fill levels per cup.
    rig = rigs.make()
    c = rig.controller
    plan = collection_plan(rig.settings)
    c.start_data_capture(series="plan")
    status = c.status()
    assert status.data_capture.source == "plan"
    assert status.data_capture.steps_left_in_cup == len(plan[0]) == 5

    totals = []
    for cup, steps in enumerate(plan[:2], start=1):
        for _ in steps:
            assert c.status().prompt is None
            c.add_data_point()
            status = rig.wait()
            assert status.history == () and status.state is State.IDLE
        # The cup's plan is done: a cup change is asked for, nothing more is dosed.
        assert status.prompt is Prompt.CUP_CHANGE and status.data_capture.steps_left_in_cup == 0
        with pytest.raises(CommandError):
            c.add_data_point()
        records = rig.db.list_data_points(f"plan-b{cup}")
        assert [r.source for r in records] == ["plan"] * len(steps)
        assert all(len(r.point.channels) == 10 for r in records)
        expected = np.cumsum(np.array(steps), axis=0)
        for record, volumes in zip(records, expected, strict=True):
            assert record.point.volumes_ml == pytest.approx(tuple(volumes), abs=1e-6)
        totals.append(total_ml(status.cup_ml))
        assert totals[-1] <= rig.settings.mixing.max_volume_ml + 1e-6
        rig.hw.world.empty_cup()
        c.confirm_cup_change()
    assert abs(totals[0] - totals[1]) > 1.0  # cups end at different fill levels
    assert c.status().data_capture.steps_left_in_cup == len(plan[2])


def test_measure_cup_measures_again_without_storing_anything(rigs):
    # T05, T09
    rig = rigs.make()
    c, world = rig.controller, rig.hw.world
    with pytest.raises(CommandError):
        c.measure_cup()  # not outside data capture
    c.start_data_capture(series="t05", random=True)
    assert not c.status().allows(Command.MEASURE_CUP)  # the cup is empty
    c.add_data_point(RECIPE)
    first = rig.wait()
    assert first.allows(Command.MEASURE_CUP)
    stored = rig.db.list_data_points()
    truth = world.cup_volumes()
    rig.states.clear()

    # T05: the same mix again, straight from where data capture waits.
    c.measure_cup()
    again = rig.wait()
    assert rig.states == [State.IDLE, State.MEASURE, State.IDLE]
    assert again.mode is Mode.DATA_CAPTURE and again.cup_ml == first.cup_ml
    assert again.last_measurement != first.last_measurement  # a new measurement
    assert (
        again.last_measurement.delta_e(first.last_measurement) < rig.settings.sensor.repeat_delta_e
    )
    assert len(again.last_channels) == 10 and again.last_channels != first.last_channels
    assert not world.stirrer_turning() and not rig.hw.sensor.led_is_on()

    # T09: stir longer, settle, measure.
    stirred = []
    rig.on_state(State.STIR, lambda: stirred.append(rig.hw.clock.now()))
    rig.on_state(State.MEASURE, lambda: stirred.append(rig.hw.clock.now()))
    rig.states.clear()
    extra = rig.settings.stirring.extra_stir_time_s
    c.measure_cup(extra_stir_s=extra)
    after = rig.wait()
    assert rig.states == [State.IDLE, State.DOSE, State.STIR, State.MEASURE, State.IDLE]
    assert stirred[1] - stirred[0] == pytest.approx(extra + rig.settings.stirring.settle_time_s)
    assert after.last_measurement.delta_e(again.last_measurement) < (
        rig.settings.stirring.extra_stir_delta_e
    )

    # Nothing was dosed and nothing was stored.
    assert world.cup_volumes() == pytest.approx(truth, abs=1e-9) and after.cup_ml == first.cup_ml
    assert rig.db.list_data_points() == stored
    assert after.data_capture.points_in_cup == 1
    for bad in (-1.0, float("nan"), "lang"):
        with pytest.raises(CommandError):
            c.measure_cup(bad)
    assert after.allows(Command.ADD_DATA_POINT)


def test_measure_cup_stops_like_any_other_flow(rigs):
    rig = rigs.make()
    c, world = rig.controller, rig.hw.world
    c.start_data_capture(series="halt", random=True)
    c.add_data_point(RECIPE)
    rig.wait()
    rig.on_state(State.STIR, lambda: rig.hw.clock.call_later(3.0, world.press_estop))
    c.measure_cup(extra_stir_s=20.0)
    status = rig.wait()
    assert status.state is State.ABORT and status.end_reason is EndReason.EMERGENCY_STOP
    assert not world.stirrer_turning() and not rig.hw.stirrer.is_armed()
    world.release_estop()
    rig.wait()
    c.acknowledge()
    assert rig.wait().state is State.IDLE

    # Not offered while a cup change is pending.
    world.empty_cup()
    c.start_data_capture(series="voll")
    while c.status().prompt is None:
        c.add_data_point()
        rig.wait()
    assert not c.status().allows(Command.MEASURE_CUP)


# Model (F20, F24) ----------------------------------------------------------------


def test_rounds_of_a_mixing_run_are_stored_as_data_points(rigs):
    optimizer = ScriptedOptimizer(corrections=[(0.0, 1.0, 0.0, 0.0, 4.0)])
    rig = rigs.make(optimizer=optimizer)
    c = rig.controller
    c.set_target(FAR_TARGET)
    rig.wait()
    c.start_mix()
    status = rig.wait()
    assert len(status.history) == 2
    records = rig.db.list_data_points(f"run-{status.run_id}")
    assert len(records) == 2
    for record, info in zip(records, status.history, strict=True):
        assert record.source == "mix"  # told apart from capture-mode points
        assert record.point.volumes_ml == info.cup_ml and record.point.lab == info.measured
        assert len(record.point.channels) == 10


def test_retrain_model_from_stored_data(rigs, tmp_path):
    rig = rigs.make({"paths": {"data_dir": str(tmp_path)}}, factories=True)
    c = rig.controller
    before = c.status()
    assert before.allows(Command.RETRAIN_MODEL)
    assert before.model.name and not before.model.fitted and before.model.comparison is None
    old_optimizer = c.optimizer

    # Too few points: a message, no fault, still Leerlauf.
    c.retrain_model()
    status = rig.wait(60.0)
    assert status.state is State.IDLE and "nicht neu erstellt" in status.message
    assert c.optimizer is old_optimizer and not status.model.fitted
    assert rig.db.list_events(kind=EventKind.FAULT) == []

    c.start_data_capture(series="train")
    for _ in range(3):
        while c.status().prompt is None:
            c.add_data_point()
            rig.wait()
        rig.hw.world.empty_cup()
        c.confirm_cup_change()
    with pytest.raises(CommandError):
        c.retrain_model()  # not in the middle of another mode
    c.end_session()

    seen = []
    c.subscribe(lambda s: seen.append((s.busy, s.model.training, s.allowed_commands)))
    c.retrain_model()
    status = rig.wait(120.0)
    assert (True, True, ()) in seen  # busy while it fits, and nothing else is offered
    assert status.state is State.IDLE and not status.busy and not status.model.training
    assert status.message.startswith("Modell neu erstellt: ")
    assert "auf den Prüfdaten" in status.message
    assert status.model.fitted and status.model.trained_at is not None
    comparison = status.model.comparison
    assert comparison["chosen"] == status.model.name and comparison["n_points"] == 15
    json.dumps(status.to_dict())
    assert (tmp_path / "models" / "mischmodell.json").is_file()
    assert c.optimizer is not old_optimizer and c.model.fitted

    # The new model is the one the next recipe comes from.
    c.set_target(Lab.from_hex("#f1c40f"), "hex")
    status = rig.wait(60.0)
    assert status.state is State.RECIPE and status.recipe is not None
    assert not status.allows(Command.RETRAIN_MODEL)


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


def lay_patch(rig, lab, coverage=0.3) -> None:
    """Lay one strip of the colour fan at the patch place in the photo box."""
    rig.hw.world.scene = ObjectScene(((lab, 1.0),), coverage=coverage)


def test_camera_calibration_from_single_patches(rigs):
    # F11, F53: a colour fan, one frame per patch.
    rig = rigs.make(calibrated=False)
    c, world = rig.controller, rig.hw.world
    card = default_card()
    idle = c.status()
    assert idle.camera_calibration_default == "patches"
    assert idle.allows(Command.START_PATCH_CALIBRATION) and not idle.allows(Command.CAPTURE)

    c.start_patch_calibration()
    status = c.status()
    info = status.calibration
    assert status.mode is Mode.CALIBRATE_CAMERA_PATCHES and status.prompt is Prompt.FLAT_FRAME
    assert info.kind == "camera_patches" and info.flat == "pending"
    assert (info.usable, info.needed, info.can_finish) == (0, 7, False)
    assert [p.state for p in info.patches] == ["open"] * 24 and info.patches_total == 24
    assert set(status.allowed_commands) == {
        Command.END_SESSION,
        Command.CAPTURE_FLAT_FRAME,
        Command.SKIP_FLAT_FRAME,
    }

    # A flat frame with something in the box: German reason, try again.
    lay_patch(rig, card.patches[0].lab)
    c.capture_flat_frame()
    status = rig.wait()
    assert status.message.startswith("Das Weissbild ist nicht brauchbar: ")
    assert_german(status.message)
    assert status.calibration.flat == "pending" and status.state is State.IDLE

    world.scene = ObjectScene()
    c.capture_flat_frame()
    status = rig.wait()
    assert status.message is None and status.calibration.flat == "done"
    assert status.prompt is Prompt.PLACE_PATCH
    assert status.calibration.next_patch == 0
    assert status.calibration.next_patch_name == card.patches[0].name
    assert State.CAPTURE in rig.states

    # A strip that does not cover the patch place: refused, nothing taken.
    lay_patch(rig, card.patches[0].lab, coverage=0.02)
    c.capture_patch()
    status = rig.wait()
    assert status.message.startswith("Das Farbfeld ist nicht auswertbar: ")
    assert_german(status.message)
    assert status.calibration.patches_measured == () and status.calibration.next_patch == 0

    for index in range(6):
        assert c.status().calibration.next_patch == index
        lay_patch(rig, card.patches[index].lab)
        c.capture_patch()
        status = rig.wait()
        assert status.message is None
        assert status.calibration.usable == index + 1
    assert not status.calibration.can_finish  # six of seven
    assert not status.allows(Command.FINISH_PATCH_CALIBRATION)
    with pytest.raises(CommandError):
        c.finish_patch_calibration()

    # Out of order, a wrong strip taken out again, one repeated.
    lay_patch(rig, card.patches[20].lab)
    c.capture_patch(20)
    status = rig.wait()
    assert status.calibration.patches_measured == (0, 1, 2, 3, 4, 5, 20)
    assert status.calibration.can_finish and status.calibration.next_patch == 6
    c.remove_patch(20)
    status = c.status()
    assert status.calibration.patches[20].state == "open" and not status.calibration.can_finish
    for bad in (20, 99):
        with pytest.raises(CommandError):
            c.remove_patch(bad)
    lay_patch(rig, card.patches[3].lab)
    c.capture_patch(3)
    assert rig.wait().calibration.usable == 6

    for index in range(6, 24):
        lay_patch(rig, card.patches[index].lab)
        c.capture_patch()
        status = rig.wait()
    assert status.prompt is None and status.calibration.next_patch is None
    with pytest.raises(CommandError):
        c.capture_patch()  # all captured; a number would repeat one
    assert rig.db.latest_calibration(CalibrationKind.CAMERA) is None  # nothing stored yet

    c.finish_patch_calibration()
    status = rig.wait(60.0)
    info = status.calibration
    assert status.state is State.IDLE and status.mode is Mode.CALIBRATE_CAMERA_PATCHES
    assert info.saved and status.message.startswith("Kamerakalibrierung gespeichert: ")
    assert info.residual_delta_e < 3.0 and info.max_delta_e >= info.residual_delta_e
    usable = [p for p in info.patches if p.state == "ok"]
    assert len(usable) == info.usable >= 20
    assert all(p.delta_e is not None for p in usable)
    assert all(p.delta_e is None for p in info.patches if p.state == "saturated")
    json.dumps(status.to_dict())

    # Stored with its date and in use at once.
    record = rig.db.latest_calibration(CalibrationKind.CAMERA)
    assert record.created_at == status.calibrated.camera
    assert record.data["card"] == card.name and record.data["n_patches"] == info.usable
    assert record.data["residual_delta_e"] == pytest.approx(info.residual_delta_e)

    c.end_session()
    status = c.status()
    assert status.mode is Mode.NONE and status.allows(Command.CAPTURE)
    colours = (Lab.from_hex("#c0392b"), Lab.from_hex("#2980b9"))
    world.scene = ObjectScene(tuple(zip(colours, (2.0, 1.0), strict=True)), 0.6)
    c.capture()
    found = rig.wait().candidates
    for colour in colours:
        assert min(candidate.lab.delta_e(colour) for candidate in found) < 4.0


def test_patch_calibration_without_flat_frame_and_with_too_similar_patches(rigs):
    rig = rigs.make(calibrated=False)
    c = rig.controller
    c.start_patch_calibration()
    with pytest.raises(CommandError):
        c.capture_patch()  # decide about the flat frame first
    c.skip_flat_frame()
    status = c.status()
    assert status.calibration.flat == "skipped" and status.prompt is Prompt.PLACE_PATCH
    assert status.allows(Command.CAPTURE_FLAT_FRAME)  # still possible later
    assert not status.allows(Command.SKIP_FLAT_FRAME)

    # Seven strips, but all of them grey: enough in number, not in colour.
    greys = [i for i, p in enumerate(default_card().patches) if abs(p.lab.a) + abs(p.lab.b) < 4]
    for index in range(7):
        lay_patch(rig, Lab(20.0 + 10.0 * index, 0.0, 0.0))
        c.capture_patch(index)
        rig.wait()
    assert greys and c.status().calibration.can_finish
    c.finish_patch_calibration()
    status = rig.wait(60.0)
    assert status.message.startswith("Die Kalibrierung lässt sich nicht berechnen: ")
    assert_german(status.message)
    assert not status.calibration.saved and status.calibrated.camera is None
    assert rig.db.latest_calibration(CalibrationKind.CAMERA) is None
    assert status.state is State.IDLE and rig.db.list_events(kind=EventKind.FAULT) == []
    assert status.allows(Command.CAPTURE_PATCH)  # repeat patches and try again


def test_which_camera_calibration_the_dashboard_offers_is_a_setting(rigs):
    rig = rigs.make({"control": {"camera_calibration_default": "card"}})
    status = rig.controller.status()
    assert status.camera_calibration_default == "card"
    # Both stay available whatever the default is.
    assert status.allows(Command.START_CAMERA_CALIBRATION)
    assert status.allows(Command.START_PATCH_CALIBRATION)
    with pytest.raises(ConfigError):
        Settings().with_overrides({"control": {"camera_calibration_default": "grid"}})


def test_calibration_reasons_are_german_for_card_patch_flat_and_fit():
    for subject, start in (
        ("card", "Die Referenzkarte ist nicht auswertbar"),
        ("patch", "Das Farbfeld ist nicht auswertbar"),
        ("flat", "Das Weissbild ist nicht brauchbar"),
        ("fit", "Die Kalibrierung lässt sich nicht berechnen"),
    ):
        for reason in REASONS:
            for patch in (None, 4):
                message = calibration_problem(
                    CalibrationError("english text", reason, patch), subject
                )
                assert message.startswith(start) and message.endswith(".")
                assert_german(message)
        assert calibration_problem(ValueError("something unmapped"), subject) == f"{start}."
    no_layout = calibration_problem(CalibrationError("english", "no_layout"), "card")
    assert no_layout == (
        "Die Referenzkarte ist nicht auswertbar: die geladene Referenz ist eine Liste "
        "einzelner Farbfelder ohne Raster, bitte die Kamerakalibrierung mit Einzelfeldern "
        "verwenden."
    )
    error = CalibrationError("patch 9 (x) is not one flat colour", "not_flat", 4)
    # The attributes decide, not the wording.
    assert "Farbfeld 4 ist nicht einfarbig" in calibration_problem(error, "card")
    assert "Karte" in calibration_problem(error, "card")
    assert "Karte" not in calibration_problem(error, "patch")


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


# Texts: everything the user reads is German -------------------------------------

ENGLISH = re.compile(
    r"\b(patch|the|is|not|are|needed|there|at least|data points|expected|only|card|flat)\b"
    r"|_|[a-z]+-[a-z]+ [a-z]+ needs"
)


def assert_german(text: str) -> None:
    assert text and not ENGLISH.search(text), text
    assert "ß" not in text


def test_every_command_has_a_german_name_for_refusals(rigs):
    assert set(COMMAND_TEXT) == {command.value for command in Command}
    rig = rigs.make()
    c = rig.controller
    for name in ("start_mix", "acknowledge", "measure_cup", "save_calibration", "reset"):
        with pytest.raises(CommandError) as refused:
            getattr(c, name)()
        message = str(refused.value)
        assert message == f"«{COMMAND_TEXT[name]}» ist im Zustand Leerlauf nicht möglich."
        assert name not in message
        assert_german(message)
    for text in (*PROMPT_TEXT.values(), *END_REASON_TEXT.values(), *COMMAND_TEXT.values()):
        assert_german(text)


@pytest.mark.parametrize(
    ("technical", "german"),
    [
        (
            "patch 3 (orange) is not one flat colour: the card is not at the configured place",
            "Die Referenzkarte ist nicht auswertbar: Farbfeld 3 ist nicht einfarbig, "
            "die Karte liegt nicht am vorgesehenen Ort.",
        ),
        (
            "patch 12 (x) covers only 4 pixels",
            "Die Referenzkarte ist nicht auswertbar: Farbfeld 12 ist im Bild zu klein.",
        ),
        ("only 5 usable patches, the 'linear' correction needs 8", None),
        ("mean residual Delta E 9.1 is above 5.0: this is not the reference card", None),
        ("expected a uint8 RGB frame of shape (height, width, 3)", None),
        ("some new reason nobody has mapped yet", "Die Referenzkarte ist nicht auswertbar."),
    ],
)
def test_card_problems_are_explained_in_german(technical, german):
    message = card_problem(technical)
    assert message.startswith("Die Referenzkarte ist nicht auswertbar")
    assert_german(message)
    if german is not None:
        assert message == german


def test_messages_of_failed_calibration_and_training_are_german(rigs, tmp_path):
    rig = rigs.make({"paths": {"data_dir": str(tmp_path)}}, factories=True)
    c, world = rig.controller, rig.hw.world

    c.start_camera_calibration()
    for scene in (ObjectScene(), ObjectScene(((FAR_TARGET, 1.0),), 0.9)):
        world.scene = scene
        c.capture_camera_calibration()
        status = rig.wait()
        assert_german(status.message)
        assert status.message.startswith("Die Referenzkarte ist nicht auswertbar: ")
    # The technical text is kept, in the event log.
    logged = [e for e in rig.db.list_events(kind=EventKind.INFO) if e.details]
    assert len(logged) == 2 and all(e.details["error"] for e in logged)
    assert all(e.message.startswith("Die Referenzkarte") for e in logged)
    c.end_session()

    c.start_data_capture(series="wenig")
    for _ in range(3):
        c.add_data_point()
        rig.wait()
    c.end_session()
    c.retrain_model()
    status = rig.wait(60.0)
    assert status.message == (
        "Das Modell wurde nicht neu erstellt: zu wenig Datenpunkte "
        "(mindestens 10 nötig, vorhanden 3)."
    )
    assert model_fitted("absorption", 1.234) == (
        "Modell neu erstellt: Absorptionsmodell, mittleres Delta E 1.2 auf den Prüfdaten"
    )
    assert "neuronales Netz" in model_fitted("neural-net", 2.0)
