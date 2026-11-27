"""State machine of F03 and the guard in front of the actuators (F06).

The machine only knows which state may follow which. The guard is the single
door through which the control layer reaches pumps and stirrer: a pump runs
only in Dosieren, the stirrer is switched on only in Rühren.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping

from klex.control.state import State
from klex.hal.interfaces import Hardware, PumpRun

_S = State

TRANSITIONS: Mapping[State, frozenset[State]] = {
    # Leerlauf is also where the guided flows (data capture, calibration)
    # wait between two steps, which is why single steps start from here.
    _S.IDLE: frozenset({_S.CAPTURE, _S.RECIPE, _S.DOSE, _S.MEASURE}),
    _S.CAPTURE: frozenset({_S.SELECT, _S.IDLE}),
    _S.SELECT: frozenset({_S.RECIPE, _S.CAPTURE, _S.IDLE}),
    _S.RECIPE: frozenset({_S.DOSE, _S.CAPTURE, _S.IDLE}),
    _S.DOSE: frozenset({_S.STIR, _S.IDLE}),
    _S.STIR: frozenset({_S.MEASURE}),
    _S.MEASURE: frozenset({_S.EVALUATE, _S.IDLE}),
    _S.EVALUATE: frozenset({_S.CORRECT, _S.DONE}),
    _S.CORRECT: frozenset({_S.DOSE, _S.DONE}),
    _S.DONE: frozenset({_S.IDLE}),
    _S.ABORT: frozenset({_S.IDLE}),
}
"""Allowed next states. Abbruch is reachable from every state and not listed."""

PUMP_STATES = frozenset({State.DOSE})
STIRRER_STATES = frozenset({State.STIR})


class IllegalTransition(RuntimeError):
    """A flow tried to leave the fixed state sequence of F03."""


class ActuatorNotAllowed(RuntimeError):
    """An actuator was commanded in a state that is not meant for it (F03)."""


class StateMachine:
    """Current state plus the transition rule. Starts in Leerlauf (F06)."""

    def __init__(self) -> None:
        self._state = State.IDLE
        self._lock = threading.Lock()

    @property
    def state(self) -> State:
        return self._state

    def can(self, new: State) -> bool:
        current = self._state
        return new is current or new is State.ABORT or new in TRANSITIONS[current]

    def to(self, new: State) -> State:
        """Change state. Returns the previous one. Staying put is allowed."""
        with self._lock:
            previous = self._state
            if not (new is previous or new is State.ABORT or new in TRANSITIONS[previous]):
                raise IllegalTransition(f"{previous.value} -> {new.value} is not allowed")
            self._state = new
            return previous


class GuardedActuators:
    """Pumps and stirrer, usable only in the states meant for them.

    Switching off is always allowed. The hardware layer adds its own rules
    below this one (armed, one pump at a time).
    """

    def __init__(self, hw: Hardware, machine: StateMachine) -> None:
        self._hw = hw
        self._machine = machine

    def run_pump(self, channel: int, seconds: float) -> PumpRun:
        state = self._machine.state
        if state not in PUMP_STATES:
            raise ActuatorNotAllowed(f"pump commanded in state {state.value}")
        return self._hw.pumps.run(channel, seconds)

    def stirrer_on(self) -> None:
        state = self._machine.state
        if state not in STIRRER_STATES:
            raise ActuatorNotAllowed(f"stirrer commanded in state {state.value}")
        self._hw.stirrer.on()

    def stirrer_off(self) -> None:
        self._hw.stirrer.off()
