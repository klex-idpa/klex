"""F06, F30, F60 to F63 at the level of the hardware abstraction."""

from __future__ import annotations

import threading

import pytest

from klex.hal import (
    Component,
    DisplayStatus,
    FaultKind,
    HardwareFault,
    SafetyViolation,
)
from klex.hal.sim import SimConfig, create_sim_hardware


def test_no_pump_output_before_initialisation(raw_hw):
    # F06: after power-on nothing reaches the pumps or the stirrer.
    assert not raw_hw.pumps.is_armed()
    with pytest.raises(SafetyViolation):
        raw_hw.pumps.run(0, 1.0)
    with pytest.raises(SafetyViolation):
        raw_hw.stirrer.on()
    raw_hw.clock.sleep(5.0)
    assert raw_hw.world.pump_flowing() is None
    assert not raw_hw.world.stirrer_turning()
    assert raw_hw.world.total_volume() == 0.0


def test_initialise_arms_but_switches_nothing_on(raw_hw):
    assert raw_hw.initialise() == []
    assert raw_hw.pumps.is_armed() and raw_hw.stirrer.is_armed()
    assert raw_hw.pumps.running() is None
    assert not raw_hw.stirrer.is_on()
    raw_hw.clock.sleep(5.0)
    assert raw_hw.world.total_volume() == 0.0


def test_each_pump_runs_alone_and_stops(hw):
    # T02
    for channel in range(5):
        before = hw.world.cup_volumes()
        run = hw.pumps.run(channel, 2.0)
        after = hw.world.cup_volumes()
        assert run.completed and run.actual_s == pytest.approx(2.0)
        assert hw.pumps.running() is None
        changed = [i for i in range(5) if after[i] != before[i]]
        assert changed == [channel]
    settled = hw.world.cup_volumes()
    hw.clock.sleep(30.0)
    assert hw.world.cup_volumes() == settled


def test_second_pump_is_refused_while_one_runs(hw):
    # F30. The second command arrives in the middle of the first run.
    seen: dict[str, object] = {}

    def start_second_pump() -> None:
        seen["running"] = hw.pumps.running()
        try:
            hw.pumps.run(1, 1.0)
        except SafetyViolation as exc:
            seen["error"] = exc

    hw.clock.call_later(1.0, start_second_pump)
    run = hw.pumps.run(0, 3.0)

    assert seen["running"] == 0
    assert isinstance(seen["error"], SafetyViolation)
    assert run.completed
    volumes = hw.world.cup_volumes()
    assert volumes[0] > 0 and volumes[1] == 0.0


def test_second_pump_is_refused_from_another_thread():
    # Same rule with real concurrency: the clock follows real time here.
    hw = create_sim_hardware(config=SimConfig(speed=50.0))
    hw.initialise()
    results: list[object] = []
    first = threading.Thread(target=lambda: results.append(hw.pumps.run(0, 10.0)))
    first.start()
    while hw.pumps.running() is None:
        # A pump thread that died must fail the test, not hang it.
        assert first.is_alive()
    with pytest.raises(SafetyViolation):
        hw.pumps.run(1, 1.0)
    first.join(timeout=5)
    assert results and results[0].completed
    assert hw.world.cup_volumes()[1] == 0.0


def test_invalid_pump_commands(hw, settings):
    for channel in (-1, 5, 1.0, "0", True):
        with pytest.raises(ValueError):
            hw.pumps.run(channel, 1.0)
    for seconds in (-0.1, settings.dosing.max_run_s + 1, float("nan")):
        with pytest.raises(ValueError):
            hw.pumps.run(0, seconds)
    assert hw.world.total_volume() == 0.0


def test_emergency_stop_stops_the_pump(hw):
    # F60, F61, T11: pressed two seconds into a ten second run.
    presses: list[bool] = []
    hw.estop.subscribe(presses.append)
    hw.clock.call_later(2.0, hw.world.press_estop)

    run = hw.pumps.run(0, 10.0)

    assert presses == [True]
    assert hw.estop.is_pressed()
    assert not run.completed
    assert run.actual_s == pytest.approx(2.0)
    assert hw.world.pump_flowing() is None
    assert hw.pumps.running() is None
    stopped_at = hw.world.cup_volumes()[0]
    assert stopped_at == pytest.approx(2.0 * hw.world.true_flow_ml_per_s[0], rel=0.1)
    hw.clock.sleep(60.0)
    assert hw.world.cup_volumes()[0] == stopped_at


def test_emergency_stop_stops_the_stirrer(hw):
    hw.stirrer.on()
    assert hw.world.stirrer_turning()
    hw.world.press_estop()
    assert not hw.world.stirrer_turning()
    assert not hw.stirrer.is_on()


def test_nothing_restarts_after_release_without_acknowledgement(hw):
    # F62: releasing the button changes nothing, only initialise() re-arms.
    hw.stirrer.on()
    hw.clock.call_later(1.0, hw.world.press_estop)
    hw.pumps.run(2, 5.0)
    volume = hw.world.total_volume()

    hw.world.release_estop()
    hw.clock.sleep(10.0)
    assert not hw.estop.is_pressed()
    assert hw.world.pump_flowing() is None and not hw.world.stirrer_turning()
    assert hw.world.total_volume() == volume
    with pytest.raises(SafetyViolation):
        hw.pumps.run(2, 1.0)
    with pytest.raises(SafetyViolation):
        hw.stirrer.on()

    assert hw.initialise() == []  # the user acknowledged
    assert hw.pumps.run(2, 1.0).completed


def test_initialise_does_not_arm_while_the_button_is_pressed(raw_hw):
    raw_hw.world.press_estop()
    raw_hw.initialise()
    assert not raw_hw.pumps.is_armed() and not raw_hw.stirrer.is_armed()
    with pytest.raises(SafetyViolation):
        raw_hw.pumps.run(0, 1.0)


def test_unreadable_emergency_stop_counts_as_pressed(raw_hw):
    raw_hw.world.inject_fault(Component.ESTOP)
    faults = raw_hw.initialise()
    assert [f.component for f in faults] == [Component.ESTOP]
    assert not raw_hw.pumps.is_armed()


def test_safe_stop_ends_a_run_and_disarms(hw):
    hw.clock.call_later(1.5, hw.safe_stop)
    run = hw.pumps.run(3, 6.0)
    assert not run.completed and run.actual_s == pytest.approx(1.5)
    assert not hw.pumps.is_armed() and not hw.stirrer.is_armed()
    # Safe at any time, also twice and before initialisation.
    hw.safe_stop()
    create_sim_hardware().safe_stop()


@pytest.mark.parametrize(
    ("component", "use"),
    [
        (Component.SENSOR, lambda hw: hw.sensor.read()),
        (Component.CAMERA, lambda hw: hw.camera.capture()),
        (Component.PUMPS, lambda hw: hw.pumps.run(0, 1.0)),
        (Component.STIRRER, lambda hw: hw.stirrer.on()),
        (Component.DISPLAY, lambda hw: hw.display.show(DisplayStatus("Leerlauf"))),
        (Component.ESTOP, lambda hw: hw.estop.is_pressed()),
    ],
)
def test_every_component_reports_faults_the_same_way(hw, component, use):
    # F63
    assert hw.check() == []
    hw.world.inject_fault(component, FaultKind.MISSING)

    with pytest.raises(HardwareFault) as caught:
        use(hw)
    assert caught.value.fault.component is component
    assert caught.value.fault.kind is FaultKind.MISSING
    assert [(f.component, f.kind) for f in hw.check()] == [(component, FaultKind.MISSING)]
    assert component.value in str(caught.value.fault)
    assert hw.world.total_volume() == 0.0

    hw.world.clear_fault(component)
    assert hw.check() == []
    use(hw)


def test_timeout_takes_time_and_is_reported(hw, settings):
    hw.world.inject_fault(Component.SENSOR, FaultKind.TIMEOUT)
    start = hw.clock.now()
    with pytest.raises(HardwareFault) as caught:
        hw.sensor.read()
    assert caught.value.fault.kind is FaultKind.TIMEOUT
    assert hw.clock.now() - start == pytest.approx(settings.sensor.timeout_s)


def test_missing_component_is_found_at_initialisation(raw_hw):
    raw_hw.world.inject_fault(Component.CAMERA)
    faults = raw_hw.initialise()
    assert [(f.component, f.kind) for f in faults] == [(Component.CAMERA, FaultKind.MISSING)]
    # The rest of the device still works.
    assert raw_hw.pumps.run(0, 1.0).completed
    with pytest.raises(SafetyViolation):
        raw_hw.camera.capture()


def test_sensor_and_camera_need_initialisation(raw_hw):
    with pytest.raises(SafetyViolation):
        raw_hw.sensor.read()
    with pytest.raises(SafetyViolation):
        raw_hw.camera.capture()


def test_broken_signal_wire_still_cuts_the_power(hw):
    # The message of the button gets lost, the hardware cut-off does not.
    hw.world.inject_fault(Component.ESTOP)
    hw.clock.call_later(1.0, hw.world.press_estop)
    run = hw.pumps.run(0, 4.0)
    assert run.completed  # the software noticed nothing
    assert hw.world.cup_volumes()[0] == pytest.approx(hw.world.true_flow_ml_per_s[0], rel=0.1)


def test_display_shows_state_round_and_delta_e(hw):
    # F04
    status = DisplayStatus("Messen", round=3, max_rounds=6, delta_e=4.2)
    hw.display.show(status)
    hw.display.show(DisplayStatus("Abbruch", reason="Not-Aus"))
    assert hw.display.history[0] == status
    assert hw.display.current.reason == "Not-Aus"


def test_close_leaves_everything_off(hw):
    hw.stirrer.on()
    hw.sensor.set_led(True)
    hw.close()
    assert not hw.world.stirrer_turning()
    assert not hw.world.led_on
    with pytest.raises(SafetyViolation):
        hw.pumps.run(0, 1.0)


def test_failed_reinitialisation_leaves_actuators_disarmed(hw):
    hw.world.inject_fault(Component.PUMPS)
    hw.world.inject_fault(Component.STIRRER, FaultKind.IO)
    faults = hw.initialise()
    assert {f.component for f in faults} == {Component.PUMPS, Component.STIRRER}
    assert not hw.pumps.is_armed() and not hw.stirrer.is_armed()


def test_initialise_ends_a_run_in_progress(hw):
    # Same behaviour as the real pump bank: re-initialising switches the pump
    # off, and the interrupted run must say so instead of reporting a full dose.
    hw.clock.call_later(2.0, hw.pumps.initialise)
    run = hw.pumps.run(0, 10.0)

    assert not run.completed
    assert run.actual_s == pytest.approx(2.0)
    assert hw.world.pump_flowing() is None
    assert hw.world.cup_volumes()[0] == pytest.approx(2.0 * hw.world.true_flow_ml_per_s[0], rel=0.1)
    # The bank is armed again and free for the next run.
    assert hw.pumps.is_armed() and hw.pumps.running() is None
    volume = hw.world.cup_volumes()[0]
    hw.clock.sleep(30.0)
    assert hw.world.cup_volumes()[0] == volume
    assert hw.pumps.run(1, 1.0).completed


def test_initialise_of_the_whole_device_ends_a_run_and_stops_the_stirrer(hw):
    hw.stirrer.on()
    hw.clock.call_later(1.0, hw.initialise)
    run = hw.pumps.run(3, 5.0)
    assert not run.completed and run.actual_s == pytest.approx(1.0)
    assert not hw.stirrer.is_on() and not hw.world.stirrer_turning()
    assert hw.stirrer.is_armed() and hw.pumps.is_armed()


def test_safe_stop_and_close_end_a_run_in_progress(hw):
    hw.clock.call_later(1.0, hw.pumps.close)
    run = hw.pumps.run(2, 5.0)
    assert not run.completed and run.actual_s == pytest.approx(1.0)
    assert not hw.pumps.is_armed() and hw.pumps.running() is None
    with pytest.raises(SafetyViolation):
        hw.pumps.run(2, 1.0)
