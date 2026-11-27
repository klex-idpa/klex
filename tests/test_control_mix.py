from __future__ import annotations

import json

import pytest
from controlkit import FAR_TARGET, RECIPE, Rigs, ScriptedOptimizer

from klex.api.db import EventKind, RunMode
from klex.color import Lab, total_ml
from klex.control import Command, CommandError, EndReason, Mode, State
from klex.hal.sim import ObjectScene

REGULAR_ENDS = {
    EndReason.REACHED,
    EndReason.MAX_ROUNDS,
    EndReason.MAX_VOLUME,
    EndReason.MAX_TIME,
    EndReason.NO_IMPROVEMENT,
}


@pytest.fixture
def rigs():
    rigs = Rigs()
    yield rigs
    rigs.close()


def test_full_run_ends_in_fertig_for_a_reachable_target(rigs):
    # F50, F42, F45
    rig = rigs.make()
    c = rig.controller
    target = rig.measured_colour()
    rig.states.clear()

    c.set_target(target, "lab")
    status = rig.wait()
    assert status.state is State.RECIPE and status.mode is Mode.MIX
    assert status.recipe.volumes_ml == RECIPE and status.recipe.expected_delta_e == 1.0  # F22
    assert rig.hw.world.total_volume() == 0.0  # nothing moves before the start command
    assert status.allows(Command.START_MIX)

    c.start_mix()
    status = rig.wait()
    assert status.state is State.DONE
    assert status.end_reason is EndReason.REACHED
    assert status.last_delta_e <= rig.settings.mixing.delta_e_limit
    assert rig.states == [
        State.IDLE, State.RECIPE, State.DOSE, State.STIR, State.MEASURE, State.EVALUATE,
        State.DONE,
    ]  # fmt: skip
    assert status.round == 1 and status.max_rounds == 6
    assert status.allowed_commands == (Command.RESET,)

    # F31: the book of the cup matches what is really in it.
    assert status.cup_ml == pytest.approx(rig.hw.world.cup_volumes(), abs=0.5)
    assert rig.hw.world.unmixed_share() < 0.01  # F33: stirred before the measurement
    assert rig.hw.world.pump_flowing() is None and not rig.hw.world.stirrer_turning()

    # F45: run and round are in the database.
    run = rig.db.get_run(status.run_id)
    assert run.mode is RunMode.MIX and run.end_reason == EndReason.REACHED
    assert run.target == target and run.target_source == "lab"
    assert run.recipe_ml == RECIPE and run.finished_at is not None
    assert run.final_delta_e == pytest.approx(status.last_delta_e)
    (first,) = rig.db.list_rounds(run.id)
    assert first.number == 1 and first.outcome == EndReason.REACHED
    assert first.cup_ml == status.cup_ml and first.measured == status.last_measurement

    # F04: the display shows state, round and deviation.
    shown = rig.hw.display.current
    assert shown.state == "Fertig" and (shown.round, shown.max_rounds) == (1, 6)
    assert shown.delta_e == pytest.approx(status.last_delta_e)
    assert "Dosieren" in [d.state for d in rig.hw.display.history]

    json.dumps(status.to_dict())
    c.reset()
    status = c.status()
    assert status.state is State.IDLE and status.mode is Mode.NONE and status.target is None


def test_run_with_the_real_model_and_optimizer(rigs):
    # The factories behind the seams (placeholders until S2 and S3 are merged).
    rig = rigs.make(factories=True)
    c = rig.controller
    c.set_target(Lab.from_hex("#f1c40f"), "hex")
    status = rig.wait()
    assert status.recipe.reachable
    c.start_mix()
    status = rig.wait(60.0)
    assert status.state is State.DONE
    assert status.end_reason in REGULAR_ENDS
    assert 1 <= len(status.history) <= rig.settings.mixing.max_rounds
    assert total_ml(status.cup_ml) <= rig.settings.mixing.max_volume_ml + 1e-6
    assert rig.db.get_run(status.run_id).end_reason == status.end_reason


def test_unreachable_target_never_starts_a_pump(rigs):
    # F22, T08
    rig = rigs.make(optimizer=ScriptedOptimizer(reachable=False))
    c = rig.controller
    c.set_target(FAR_TARGET)
    status = rig.wait()
    assert status.state is State.RECIPE
    assert status.recipe is not None and not status.recipe.reachable
    assert status.recipe.expected_delta_e > rig.settings.mixing.unreachable_delta_e
    assert "nicht erreichbar" in status.message
    assert not status.allows(Command.START_MIX)
    with pytest.raises(CommandError):
        c.start_mix()
    rig.wait()
    assert rig.hw.world.total_volume() == 0.0
    assert State.DOSE not in rig.states

    (run,) = rig.db.list_runs()
    assert run.end_reason == EndReason.UNREACHABLE and rig.db.list_rounds(run.id) == []
    # Another target can be entered straight away.
    assert status.allows(Command.SET_TARGET)


LIMITS = [
    (EndReason.MAX_ROUNDS, {"max_rounds": 3}, [(0.0, 0.0, 0.0, 0.0, 3.0)], 3),
    (EndReason.MAX_VOLUME, {}, [(0.0, 0.0, 0.0, 0.0, 30.0)], 3),
    (EndReason.MAX_TIME, {"max_total_time_s": 110.0}, [(0.0, 0.0, 0.0, 0.0, 3.0)], None),
    (EndReason.NO_IMPROVEMENT, {}, [], 1),
]


@pytest.mark.parametrize(("reason", "mixing", "corrections", "rounds"), LIMITS)
def test_each_limit_ends_the_run_with_its_own_reason(rigs, reason, mixing, corrections, rounds):
    # F44, F32, T08
    optimizer = ScriptedOptimizer(corrections=corrections, repeat=True)
    rig = rigs.make({"mixing": mixing}, optimizer=optimizer)
    c = rig.controller
    c.set_target(FAR_TARGET)
    rig.wait()
    started = rig.hw.clock.now()
    c.start_mix()
    status = rig.wait()
    limits = rig.settings.mixing

    assert status.state is State.DONE
    assert status.end_reason is reason
    assert status.last_delta_e > limits.delta_e_limit
    if rounds is not None:
        assert len(status.history) == rounds
    assert len(status.history) <= limits.max_rounds
    assert rig.hw.clock.now() - started <= limits.max_total_time_s
    # The cup never holds more than 100 ml: by the book exactly, in truth
    # within the dosing tolerance of F34.
    assert total_ml(status.cup_ml) <= limits.max_volume_ml + 1e-6
    assert rig.hw.world.total_volume() <= limits.max_volume_ml * (1 + rig.settings.dosing.tolerance)

    run = rig.db.get_run(status.run_id)
    stored = rig.db.list_rounds(run.id)
    assert run.end_reason == reason
    assert [r.outcome for r in stored] == [None] * (len(stored) - 1) + [reason]
    assert [r.number for r in stored] == list(range(1, len(stored) + 1))
    assert all(r.delta_e is not None and r.measured is not None for r in stored)
    assert rig.hw.display.current.reason == status.reason_text


def test_corrections_only_add_and_are_dosed_one_pump_at_a_time(rigs):
    # F30, F43
    optimizer = ScriptedOptimizer(
        corrections=[(1.0, 2.0, 0.0, 0.0, 3.0), (0.0, 0.0, 4.0, 1.0, 0.0)]
    )
    rig = rigs.make(optimizer=optimizer)
    seen = set()
    rig.controller.subscribe(lambda s: seen.add(rig.hw.pumps.running()))
    rig.controller.set_target(FAR_TARGET)
    rig.wait()
    rig.controller.start_mix()
    status = rig.wait()
    assert status.end_reason is EndReason.NO_IMPROVEMENT and len(status.history) == 3
    assert status.history[1].dosed_ml == pytest.approx((1.0, 2.0, 0.0, 0.0, 3.0), abs=1e-6)
    assert status.history[2].dosed_ml == pytest.approx((0.0, 0.0, 4.0, 1.0, 0.0), abs=1e-6)
    assert status.cup_ml == pytest.approx((6.0, 2.0, 9.0, 1.0, 43.0), abs=1e-6)
    cups = [total_ml(r.cup_ml) for r in status.history]
    assert cups == sorted(cups)
    assert seen == {None}  # between two pump runs no pump is on


def test_user_abort_during_dosing(rigs):
    # F05
    rig = rigs.make()
    c = rig.controller
    c.set_target(FAR_TARGET)
    rig.wait()
    rig.on_state(State.DOSE, lambda: rig.hw.clock.call_later(7.0, c.abort))
    c.start_mix()
    status = rig.wait()

    assert status.state is State.ABORT and status.end_reason is EndReason.USER_ABORT
    assert rig.hw.world.pump_flowing() is None and not rig.hw.pumps.is_armed()
    # The interrupted dose is in the book (F31).
    assert 0 < total_ml(status.cup_ml) < total_ml(RECIPE)
    assert status.cup_ml == pytest.approx(rig.hw.world.cup_volumes(), abs=0.5)
    (event,) = rig.db.list_events(kind=EventKind.ABORT)
    assert event.run_id == status.run_id and event.details["round"] == 1
    assert rig.db.get_run(status.run_id).end_reason == EndReason.USER_ABORT
    (stored,) = rig.db.list_rounds(status.run_id)
    assert stored.outcome == EndReason.USER_ABORT and stored.measured is None
    assert status.allowed_commands == (Command.ACKNOWLEDGE,)

    c.acknowledge()
    status = rig.wait()
    assert status.state is State.IDLE and rig.hw.pumps.is_armed()


def test_abort_before_the_start_returns_to_leerlauf(rigs):
    rig = rigs.make()
    c = rig.controller
    c.set_target(FAR_TARGET)
    assert rig.wait().state is State.RECIPE
    c.abort()
    status = c.status()
    assert status.state is State.IDLE and status.recipe is None
    assert len(rig.db.list_events(kind=EventKind.ABORT)) == 1
    assert rig.hw.pumps.is_armed()  # nothing had to be made safe


def test_capture_select_and_recipe(rigs):
    # F12, F50
    rig = rigs.make()
    c = rig.controller
    colours = (Lab.from_hex("#c0392b"), Lab.from_hex("#2980b9"), Lab.from_hex("#f1c40f"))
    rig.hw.world.scene = ObjectScene(tuple(zip(colours, (3.0, 2.0, 1.0), strict=True)), 0.6)

    c.capture()
    status = rig.wait()
    assert status.state is State.SELECT
    assert len(status.candidates) >= 3
    assert not status.allows(Command.START_MIX)
    with pytest.raises(CommandError):
        c.select_colour(99)

    index = min(
        range(len(status.candidates)), key=lambda i: status.candidates[i].lab.delta_e(colours[1])
    )
    c.select_colour(index)
    status = rig.wait()
    assert status.state is State.RECIPE and status.target_source == "camera"
    assert status.target.delta_e(colours[1]) < 5.0
    assert status.candidates  # still shown, the user may choose again
    assert rig.states[-3:] == [State.CAPTURE, State.SELECT, State.RECIPE]

    # F13: direct entry replaces the choice.
    c.set_target(Lab.from_hex("#336699"), "hex")
    status = rig.wait()
    assert status.target == Lab.from_hex("#336699") and status.target_source == "hex"


def test_commands_follow_the_state_and_changes_are_pushed(rigs):
    # Chapter 4.2, Q06
    rig = rigs.make()
    c = rig.controller
    revisions = []
    c.subscribe(lambda s: revisions.append(s.revision))
    idle = c.status()
    assert idle.state is State.IDLE and not idle.busy
    assert {Command.SET_TARGET, Command.CAPTURE, Command.START_DATA_CAPTURE} <= set(
        idle.allowed_commands
    )
    for refused in (c.start_mix, c.acknowledge, c.abort, c.reset, c.confirm_cup_change):
        with pytest.raises(CommandError):
            refused()

    c.set_target(FAR_TARGET)
    rig.wait()
    busy_seen = []
    c.subscribe(lambda s: busy_seen.append(s.allowed_commands) if s.busy else None)
    c.start_mix()
    rig.wait()
    assert set(busy_seen) == {(Command.ABORT,)}
    assert revisions == sorted(set(revisions)) and len(revisions) > 10


def test_without_calibration_mixing_and_capture_are_not_offered(rigs):
    rig = rigs.make(calibrated=False)
    status = rig.controller.status()
    assert status.calibrated.sensor is None and status.calibrated.camera is None
    assert not status.allows(Command.CAPTURE) and not status.allows(Command.START_DATA_CAPTURE)
    rig.controller.set_target(FAR_TARGET)
    assert not rig.wait().allows(Command.START_MIX)
