from __future__ import annotations

import pytest

from klex.control import (
    TRANSITIONS,
    ActuatorNotAllowed,
    GuardedActuators,
    IllegalTransition,
    State,
    StateMachine,
)


def test_starts_in_leerlauf():
    # F06
    assert StateMachine().state is State.IDLE


def test_the_mixing_sequence_of_f03_is_allowed():
    machine = StateMachine()
    sequence = [
        State.CAPTURE, State.SELECT, State.RECIPE, State.DOSE, State.STIR, State.MEASURE,
        State.EVALUATE, State.CORRECT, State.DOSE, State.STIR, State.MEASURE, State.EVALUATE,
        State.DONE, State.IDLE,
    ]  # fmt: skip
    for state in sequence:
        machine.to(state)
    assert machine.state is State.IDLE


@pytest.mark.parametrize(
    ("start", "bad"),
    [
        ((), State.STIR),  # no stirring out of Leerlauf
        ((), State.DONE),
        ((State.RECIPE,), State.MEASURE),  # no measuring before dosing and stirring
        ((State.RECIPE, State.DOSE), State.MEASURE),  # F33: never measure unstirred
        ((State.RECIPE, State.DOSE, State.STIR), State.DOSE),
    ],
)
def test_steps_out_of_order_are_refused(start, bad):
    machine = StateMachine()
    for state in start:
        machine.to(state)
    before = machine.state
    assert not machine.can(bad)
    with pytest.raises(IllegalTransition):
        machine.to(bad)
    assert machine.state is before


def test_abbruch_is_reachable_from_everywhere_and_left_only_to_leerlauf():
    for state in State:
        machine = StateMachine()
        machine._state = state
        machine.to(State.ABORT)
        assert machine.state is State.ABORT
    # F62: out of Abbruch there is no way but back to Leerlauf.
    assert TRANSITIONS[State.ABORT] == {State.IDLE}


def test_actuators_only_in_their_states(hw):
    # F03: pumps only in Dosieren, stirrer only in Rühren.
    machine = StateMachine()
    guarded = GuardedActuators(hw, machine)
    for state in (State.IDLE, State.RECIPE):
        machine.to(state)
        with pytest.raises(ActuatorNotAllowed):
            guarded.run_pump(0, 1.0)
        with pytest.raises(ActuatorNotAllowed):
            guarded.stirrer_on()
    assert hw.world.total_volume() == 0.0
    assert not hw.world.stirrer_turning()

    machine.to(State.DOSE)
    assert guarded.run_pump(0, 1.0).completed
    with pytest.raises(ActuatorNotAllowed):
        guarded.stirrer_on()
    machine.to(State.STIR)
    with pytest.raises(ActuatorNotAllowed):
        guarded.run_pump(0, 1.0)
    guarded.stirrer_on()
    assert hw.world.stirrer_turning()
    guarded.stirrer_off()
    assert not hw.world.stirrer_turning()
