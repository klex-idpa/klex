"""FaultKind.STUCK: an output that could not be switched off.

The rule is the same for the simulated and the real drivers: STUCK exactly
when the driver tried to switch an output off and could not confirm it, so
that the actuator may still be running. A part that is merely missing, or a
jammed output that was never on, is MISSING or IO, never STUCK.
"""

from __future__ import annotations

import pytest
from fakes_real import FakeI2C
from test_real_actuators import Rig

from klex.hal import Component, FaultKind, HardwareFault
from klex.hal.sim import create_sim_hardware

# Simulator -----------------------------------------------------------------


@pytest.mark.parametrize("component", [Component.PUMPS, Component.STIRRER])
@pytest.mark.parametrize("kind", [FaultKind.MISSING, FaultKind.TIMEOUT, FaultKind.IO])
def test_missing_actuator_is_never_stuck(raw_hw, component, kind):
    raw_hw.world.inject_fault(component, kind)
    faults = raw_hw.initialise()
    assert [(f.component, f.kind) for f in faults] == [(component, kind)]
    assert {f.kind for f in raw_hw.check()} == {kind}


def test_stuck_cannot_be_injected(hw):
    with pytest.raises(ValueError, match="jam_output"):
        hw.world.inject_fault(Component.PUMPS, FaultKind.STUCK)


@pytest.mark.parametrize("component", [Component.PUMPS, Component.STIRRER])
def test_jammed_while_off_is_io_at_initialise(hw, component):
    # Nothing was on and no switch-off failed: the output does not respond,
    # but the actuator is not running.
    hw.world.jam_output(component)
    faults = hw.initialise()
    assert [(f.component, f.kind) for f in faults] == [(component, FaultKind.IO)]


def test_initialise_during_a_run_that_cannot_be_stopped_is_stuck(hw):
    seen: list[FaultKind] = []

    def jam_and_initialise() -> None:
        hw.world.jam_output(Component.PUMPS)
        try:
            hw.pumps.initialise()
        except HardwareFault as exc:
            seen.append(exc.fault.kind)

    hw.clock.call_later(1.0, jam_and_initialise)
    with pytest.raises(HardwareFault) as caught:
        hw.pumps.run(0, 5.0)
    assert seen == [FaultKind.STUCK]
    assert caught.value.fault.kind is FaultKind.STUCK
    assert hw.world.pump_flowing() == 0


def test_initialise_of_a_turning_jammed_stirrer_is_stuck(hw):
    hw.stirrer.on()
    hw.world.jam_output(Component.STIRRER)
    faults = hw.initialise()
    assert [(f.component, f.kind) for f in faults] == [(Component.STIRRER, FaultKind.STUCK)]
    assert hw.stirrer.check().kind is FaultKind.STUCK


def test_stuck_is_cleared_only_by_a_successful_initialise(hw):
    hw.stirrer.on()
    hw.world.jam_output(Component.STIRRER)
    with pytest.raises(HardwareFault):
        hw.stirrer.off()
    hw.world.press_estop()
    hw.world.release_estop()
    assert hw.stirrer.check().kind is FaultKind.STUCK  # the estop does not clear it
    hw.world.free_output(Component.STIRRER)
    assert hw.stirrer.check().kind is FaultKind.STUCK  # nor does the repair alone
    assert hw.initialise() == []
    assert hw.stirrer.check() is None


def test_fault_text_of_stuck():
    hw = create_sim_hardware()
    hw.initialise()
    hw.stirrer.on()
    hw.world.jam_output(Component.STIRRER)
    with pytest.raises(HardwareFault) as caught:
        hw.stirrer.off()
    assert str(caught.value.fault).startswith("stirrer: stuck (")


# Real drivers --------------------------------------------------------------


def test_real_missing_board_at_start_is_not_stuck():
    rig = Rig(bus=FakeI2C(pca=False))
    for device in (rig.pumps,):
        with pytest.raises(HardwareFault) as caught:
            device.initialise()
        assert caught.value.fault.kind is FaultKind.MISSING
        assert device.check().kind is FaultKind.MISSING


def test_real_stirrer_missing_pin_at_start_is_not_stuck():
    rig = Rig()
    rig.gpio.missing = True
    with pytest.raises(HardwareFault) as caught:
        rig.stirrer.initialise()
    assert caught.value.fault.kind is not FaultKind.STUCK
    assert rig.stirrer.check().kind is not FaultKind.STUCK


def test_real_bus_lost_at_the_start_of_a_run_is_stuck():
    # The run pulse fails and the switch-off after it fails too.
    rig = Rig()
    rig.pumps.initialise()
    rig.bus.fail_writes = True
    with pytest.raises(HardwareFault) as caught:
        rig.pumps.run(0, 1.0)
    assert caught.value.fault.kind is FaultKind.STUCK
    assert rig.pumps.check().kind is FaultKind.STUCK


def test_real_bus_lost_and_back_before_the_stop_is_not_stuck():
    # Only the stop pulse fails; the switch-off right after it works.
    rig = Rig()
    rig.pumps.initialise()
    rig.bus.fail_write_in = 1
    original = rig.pca.try_off

    def heal_then_off(channels):
        rig.bus.fail_writes = False
        return original(channels)

    rig.pca.try_off = heal_then_off
    with pytest.raises(HardwareFault) as caught:
        rig.pumps.run(0, 1.0)
    assert caught.value.fault.kind is not FaultKind.STUCK
    assert rig.pumps.check() is None


def test_real_bus_lost_during_a_run_initialise_is_stuck():
    rig = Rig()
    rig.pumps.initialise()
    seen: list[FaultKind] = []

    def lose_bus_and_initialise() -> None:
        rig.bus.dead = True
        try:
            rig.pumps.initialise()
        except HardwareFault as exc:
            seen.append(exc.fault.kind)

    rig.clock.call_later(0.5, lose_bus_and_initialise)
    with pytest.raises(HardwareFault) as caught:
        rig.pumps.run(0, 1.0)
    assert seen == [FaultKind.STUCK]
    assert caught.value.fault.kind is FaultKind.STUCK
    assert rig.pumps.check().kind is FaultKind.STUCK


def test_real_stirrer_switch_off_failure_is_stuck():
    rig = Rig()
    rig.stirrer.initialise()
    rig.stirrer.on()
    rig.gpio.outputs[17].fail = True
    with pytest.raises(HardwareFault) as caught:
        rig.stirrer.off()
    assert caught.value.fault.kind is FaultKind.STUCK
    assert rig.stirrer.check().kind is FaultKind.STUCK
    # Initialise while the line still fails: still STUCK.
    rig.gpio.outputs[17].fail = True
    with pytest.raises(HardwareFault) as caught:
        rig.stirrer.initialise()
    assert caught.value.fault.kind is FaultKind.STUCK
    rig.gpio.outputs[17].fail = False
    rig.stirrer.initialise()
    assert rig.stirrer.check() is None


def test_real_stirrer_failed_switch_on_and_off_is_stuck():
    rig = Rig()
    rig.stirrer.initialise()
    rig.gpio.outputs[17].fail = True
    with pytest.raises(HardwareFault) as caught:
        rig.stirrer.on()
    assert caught.value.fault.kind is FaultKind.STUCK
    rig.stirrer.safe_stop()
    assert rig.stirrer.check().kind is FaultKind.STUCK
