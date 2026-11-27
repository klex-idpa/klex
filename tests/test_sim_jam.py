"""The worst case of the real drivers in the simulator: an output that can no

longer be switched off (dead bus, stuck switch). Only the emergency stop, which
cuts the power, still helps.
"""

from __future__ import annotations

import pytest

from klex.hal import Component, FaultKind, HardwareFault, SafetyViolation

STIRRER_TEXT = "the stirrer could not be switched off, the hardware cut-off must be used"
PUMP_TEXT = "a pump output could not be switched off, the hardware cut-off must be used"


def test_stirrer_off_raises_and_the_stirrer_keeps_turning(hw):
    hw.stirrer.on()
    hw.world.jam_output(Component.STIRRER)

    with pytest.raises(HardwareFault) as caught:
        hw.stirrer.off()
    assert caught.value.fault.component is Component.STIRRER
    assert caught.value.fault.kind is FaultKind.STUCK
    assert "switch off" in caught.value.fault.message
    # The driver believes it is off, the plate is not.
    assert not hw.stirrer.is_on()
    assert hw.world.stirrer_turning()

    fault = hw.stirrer.check()
    assert (fault.component, fault.kind, fault.message) == (
        Component.STIRRER,
        FaultKind.STUCK,
        STIRRER_TEXT,
    )
    assert [f.message for f in hw.check()] == [STIRRER_TEXT]


def test_safe_stop_cannot_stop_a_jammed_stirrer_but_reports_it(hw):
    hw.stirrer.on()
    hw.world.jam_output(Component.STIRRER)
    hw.safe_stop()  # never raises
    assert not hw.stirrer.is_armed()
    assert hw.world.stirrer_turning()
    assert hw.stirrer.check().message == STIRRER_TEXT


def test_emergency_stop_still_stops_a_jammed_stirrer(hw):
    hw.stirrer.on()
    hw.world.jam_output(Component.STIRRER)
    with pytest.raises(HardwareFault):
        hw.stirrer.off()
    hw.world.press_estop()
    assert not hw.world.stirrer_turning()
    # The switch is still closed: with the power back the plate turns again.
    hw.world.release_estop()
    assert hw.world.stirrer_turning()


def test_jammed_stirrer_cannot_be_initialised_until_it_is_repaired(hw):
    hw.stirrer.on()
    hw.world.jam_output(Component.STIRRER)
    hw.safe_stop()

    faults = hw.initialise()
    assert [(f.component, f.kind) for f in faults] == [(Component.STIRRER, FaultKind.STUCK)]
    assert not hw.stirrer.is_armed()
    assert hw.stirrer.check().message == STIRRER_TEXT
    with pytest.raises(SafetyViolation):
        hw.stirrer.on()

    hw.world.free_output(Component.STIRRER)
    assert hw.world.stirrer_turning()  # repaired, but nobody switched it off yet
    assert hw.initialise() == []
    assert not hw.world.stirrer_turning()
    assert hw.check() == []
    hw.stirrer.on()
    hw.stirrer.off()
    assert not hw.world.stirrer_turning()


def test_jammed_stirrer_that_is_off_cannot_be_switched_on(hw):
    hw.world.jam_output(Component.STIRRER)
    # Jammed but off, and no switch-off has failed yet: IO, not STUCK.
    assert hw.stirrer.check().kind is FaultKind.IO
    with pytest.raises(HardwareFault) as caught:
        hw.stirrer.on()
    assert caught.value.fault.kind is FaultKind.STUCK
    assert not hw.stirrer.is_on() and not hw.world.stirrer_turning()
    # The real driver cannot confirm "off" either after a failed switch-on.
    assert hw.stirrer.check().message == STIRRER_TEXT


def test_pump_that_cannot_be_stopped_runs_on_and_the_run_raises(hw):
    flow = hw.world.true_flow_ml_per_s[0]
    hw.clock.call_later(2.0, lambda: hw.world.jam_output(Component.PUMPS))

    with pytest.raises(HardwareFault) as caught:
        hw.pumps.run(0, 5.0)
    assert caught.value.fault.component is Component.PUMPS
    assert caught.value.fault.kind is FaultKind.STUCK
    assert "stop pump" in caught.value.fault.message
    assert hw.pumps.running() is None

    # Liquid keeps coming after the run should have ended.
    assert hw.world.pump_flowing() == 0
    at_end = hw.world.cup_volumes()[0]
    hw.clock.sleep(10.0)
    assert hw.world.cup_volumes()[0] == pytest.approx(at_end + 10.0 * flow, rel=0.05)
    assert hw.pumps.check().message == PUMP_TEXT


def test_failed_safe_stop_of_a_running_pump_is_reported(hw):
    def jam_and_stop() -> None:
        hw.world.jam_output(Component.PUMPS)
        hw.safe_stop()

    hw.clock.call_later(1.0, jam_and_stop)
    with pytest.raises(HardwareFault):
        hw.pumps.run(3, 5.0)

    assert not hw.pumps.is_armed()
    assert hw.world.pump_flowing() == 3  # safe_stop could not stop it
    fault = hw.pumps.check()
    assert (fault.component, fault.kind, fault.message) == (
        Component.PUMPS,
        FaultKind.STUCK,
        PUMP_TEXT,
    )
    assert PUMP_TEXT in [f.message for f in hw.check()]

    # The hardware cut-off is what stops it.
    hw.world.press_estop()
    assert hw.world.pump_flowing() is None
    volume = hw.world.total_volume()
    hw.clock.sleep(20.0)
    assert hw.world.total_volume() == volume


def test_jammed_pump_bank_cannot_be_initialised_until_it_is_repaired(hw):
    hw.clock.call_later(1.0, lambda: hw.world.jam_output(Component.PUMPS))
    with pytest.raises(HardwareFault):
        hw.pumps.run(1, 2.0)
    hw.world.press_estop()
    hw.world.release_estop()
    # The output still commands the pump: with the power back it runs again.
    assert hw.world.pump_flowing() == 1

    faults = hw.initialise()
    assert [(f.component, f.kind) for f in faults] == [(Component.PUMPS, FaultKind.STUCK)]
    assert not hw.pumps.is_armed()
    assert hw.pumps.check().message == PUMP_TEXT

    hw.world.free_output(Component.PUMPS)
    assert hw.initialise() == []
    assert hw.world.pump_flowing() is None
    assert hw.check() == []
    assert hw.pumps.run(1, 1.0).completed


def test_jammed_idle_pump_bank_refuses_to_start(hw):
    hw.world.jam_output(Component.PUMPS)
    # Jammed but off, and no switch-off has failed yet: IO, not STUCK.
    assert hw.pumps.check().kind is FaultKind.IO
    with pytest.raises(HardwareFault) as caught:
        hw.pumps.run(0, 1.0)
    assert "start pump" in caught.value.fault.message
    # The switch-off after the failed start fails as well, as on the real bus.
    assert caught.value.fault.kind is FaultKind.STUCK
    assert hw.pumps.check().kind is FaultKind.STUCK
    assert hw.pumps.running() is None
    assert hw.world.total_volume() == 0.0


def test_only_actuators_can_jam_and_other_faults_are_unchanged(hw):
    with pytest.raises(ValueError):
        hw.world.jam_output(Component.SENSOR)
    assert not hw.world.output_jammed(Component.STIRRER)
    # A stirrer that is merely missing can still be "switched off" without an
    # error, as before: only a jammed output makes off() raise.
    hw.stirrer.on()
    hw.world.inject_fault(Component.STIRRER, FaultKind.MISSING)
    hw.stirrer.off()
    assert not hw.world.stirrer_turning()
