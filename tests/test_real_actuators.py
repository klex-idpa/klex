"""Real pump bank, stirrer and emergency stop against fake buses and pins.

F06, F30, F31, F33, F60 to F63 for ``klex.hal.real``.
"""

from __future__ import annotations

import threading
import time

import pytest
from fakes_real import FakeGpio, FakeI2C, FakeInput

from klex.config import ConfigError, Settings
from klex.hal import Component, FaultKind, HardwareFault, SafetyViolation
from klex.hal.real.bus import SharedI2C
from klex.hal.real.estop import RealEmergencyStop
from klex.hal.real.pca9685 import Pca9685, prescale_for
from klex.hal.real.pumps import RealPumpBank
from klex.hal.real.stirrer import RealStirrer, create_switch
from klex.hal.sim.clock import SimClock


class Rig:
    """Pump bank and stirrer on one fake I2C bus with a virtual clock."""

    def __init__(self, overrides: dict | None = None, bus: FakeI2C | None = None) -> None:
        self.settings = Settings().with_overrides({"wiring": overrides or {}})
        self.bus = bus or FakeI2C()
        self.opened = 0
        self.clock = SimClock()
        self.gpio = FakeGpio()
        wiring = self.settings.wiring
        self.i2c = SharedI2C(wiring.i2c_bus, self._open)
        self.pca = Pca9685(
            self.i2c, wiring.pca9685_address, wiring.pump_frame_hz, wiring.pca9685_oscillator_hz
        )
        self.pumps = RealPumpBank(self.settings, self.pca, self.clock)
        self.stirrer = RealStirrer(create_switch(self.settings, self.pca, self.gpio.open_output))

    def _open(self, number: int) -> FakeI2C:
        self.opened += 1
        return self.bus

    @property
    def chip(self):
        return self.bus.pca


@pytest.fixture
def rig() -> Rig:
    return Rig()


@pytest.fixture
def armed(rig: Rig) -> Rig:
    rig.pumps.initialise()
    rig.stirrer.initialise()
    return rig


def test_prescaler_follows_the_data_sheet():
    assert prescale_for(200, 25_000_000) == 30  # NXP equation 2
    assert prescale_for(50, 25_000_000) == 121
    with pytest.raises(ValueError):
        prescale_for(5, 25_000_000)


def test_nothing_touches_the_bus_before_initialisation(rig):
    # F06: building the device and even a safe stop send nothing.
    assert not rig.pumps.is_armed() and not rig.stirrer.is_armed()
    with pytest.raises(SafetyViolation):
        rig.pumps.run(0, 1.0)
    with pytest.raises(SafetyViolation):
        rig.stirrer.on()
    rig.pumps.safe_stop()
    rig.stirrer.safe_stop()
    assert rig.opened == 0
    assert rig.gpio.outputs == {}


def test_initialise_sets_the_frame_rate_and_leaves_all_outputs_off(rig):
    rig.pumps.initialise()
    assert rig.chip.reg[0xFE] == 121
    assert not rig.chip.reg[0x00] & 0x10  # awake
    assert rig.chip.frame_us() == pytest.approx(20_000, rel=0.01)
    assert rig.chip.active() == {}
    assert rig.pumps.is_armed() and rig.pumps.running() is None
    assert rig.pumps.check() is None


def test_each_pump_runs_alone_with_the_run_pulse_and_ends_off(armed):
    # T02, F30
    for channel in range(5):
        seen: dict[str, object] = {}

        def look(seen: dict[str, object] = seen) -> None:
            seen.update(active=armed.chip.active(), running=armed.pumps.running())

        armed.clock.call_later(1.0, look)
        run = armed.pumps.run(channel, 2.0)
        assert seen["running"] == channel
        assert list(seen["active"]) == [channel]
        assert seen["active"][channel] == pytest.approx(500, abs=5)
        assert run.completed and run.actual_s == pytest.approx(2.0)
        assert armed.chip.active() == {}
        assert armed.pumps.running() is None
    armed.clock.sleep(30.0)
    assert armed.chip.active() == {}


def test_a_run_ends_with_the_trimmed_stop_pulse_and_then_no_signal():
    rig = Rig({"pump_stop_trim_us": [0, 0, 40, 0, 0], "pump_pwm_channels": [8, 9, 10, 11, 12]})
    rig.pumps.initialise()
    rig.chip.history.clear()
    rig.pumps.run(2, 1.0)
    states = [state for channel, state in rig.chip.history if channel == 10]
    assert states[0] == pytest.approx(500, abs=5)
    assert states[1] == pytest.approx(1540, abs=5)
    assert states[-1] == "off"
    assert {channel for channel, _ in rig.chip.history} == {10}


def test_reversed_pump_and_no_stop_pulse():
    rig = Rig({"pump_run_pulse_us": [2500, 500, 500, 500, 500], "pump_stop_hold_s": 0.0})
    rig.pumps.initialise()
    rig.chip.history.clear()
    rig.pumps.run(0, 1.0)
    assert [s for _, s in rig.chip.history] == [pytest.approx(2500, abs=5), "off"]


def test_second_pump_is_refused_while_one_runs(armed):
    seen: dict[str, object] = {}

    def start_second() -> None:
        try:
            armed.pumps.run(1, 1.0)
        except SafetyViolation as exc:
            seen["error"] = exc
        seen["active"] = armed.chip.active()

    armed.clock.call_later(1.0, start_second)
    run = armed.pumps.run(0, 3.0)
    assert isinstance(seen["error"], SafetyViolation)
    assert list(seen["active"]) == [0]
    assert run.completed


def test_no_other_pump_starts_during_the_stop_pulse(armed):
    # The first pump still gets its stop pulse; the bank counts as busy until
    # its output is off.
    seen: dict[str, object] = {}

    def during_stop_hold() -> None:
        seen["running"] = armed.pumps.running()
        try:
            armed.pumps.run(1, 1.0)
        except SafetyViolation as exc:
            seen["error"] = exc

    armed.clock.call_later(2.1, during_stop_hold)
    armed.pumps.run(0, 2.0)
    assert seen["running"] == 0 and isinstance(seen["error"], SafetyViolation)


def test_invalid_pump_commands_send_nothing(armed):
    armed.chip.history.clear()
    for channel in (-1, 5, 1.0, "0", True):
        with pytest.raises(ValueError):
            armed.pumps.run(channel, 1.0)
    for seconds in (-0.1, armed.settings.dosing.max_run_s + 1, float("nan")):
        with pytest.raises(ValueError):
            armed.pumps.run(0, seconds)
    assert armed.chip.history == []


def test_safe_stop_ends_the_run_and_nothing_restarts(armed):
    # F61, F62
    armed.stirrer.on()
    armed.clock.call_later(1.5, armed.pumps.safe_stop)
    armed.clock.call_later(1.5, armed.stirrer.safe_stop)
    run = armed.pumps.run(3, 6.0)
    assert not run.completed and run.actual_s == pytest.approx(1.5)
    assert armed.chip.active() == {}
    assert not armed.pumps.is_armed() and not armed.stirrer.is_armed()
    assert not armed.stirrer.is_on()
    with pytest.raises(SafetyViolation):
        armed.pumps.run(3, 1.0)
    with pytest.raises(SafetyViolation):
        armed.stirrer.on()
    armed.clock.sleep(60.0)
    assert armed.chip.active() == {}
    armed.pumps.initialise()  # the user acknowledged
    assert armed.pumps.run(3, 1.0).completed


def test_safe_stop_skips_the_stop_pulse(armed):
    armed.chip.history.clear()
    armed.clock.call_later(1.0, armed.pumps.safe_stop)
    armed.pumps.run(0, 5.0)
    states = [state for channel, state in armed.chip.history if channel == 0]
    assert states[0] == pytest.approx(500, abs=5)
    assert set(states[1:]) == {"off"}


def test_missing_controller_is_a_fault_and_leaves_the_bank_disarmed():
    rig = Rig(bus=FakeI2C(pca=False))
    with pytest.raises(HardwareFault) as caught:
        rig.pumps.initialise()
    assert caught.value.fault.component is Component.PUMPS
    assert caught.value.fault.kind is FaultKind.MISSING
    assert not rig.pumps.is_armed()
    assert rig.pumps.check().kind is FaultKind.MISSING


def test_missing_i2c_library_is_a_fault_not_a_crash():
    rig = Rig()

    def no_library(number: int):
        raise ImportError("No module named 'smbus2'")

    rig.i2c._opener = no_library
    with pytest.raises(HardwareFault) as caught:
        rig.pumps.initialise()
    assert caught.value.fault.kind is FaultKind.MISSING
    assert "smbus2" in caught.value.fault.message


def test_bus_failure_at_the_start_of_a_run(armed):
    armed.bus.fail_writes = True
    with pytest.raises(HardwareFault) as caught:
        armed.pumps.run(0, 1.0)
    assert caught.value.fault.component is Component.PUMPS
    assert armed.pumps.running() is None
    # The output could not be confirmed off: this stays visible.
    assert "could not be switched off" in armed.pumps.check().message
    armed.bus.fail_writes = False
    armed.pumps.initialise()
    assert armed.pumps.check() is None


def test_bus_failure_while_stopping_is_reported(armed):
    armed.bus.fail_write_in = 1  # the run pulse goes out, the stop pulse fails
    with pytest.raises(HardwareFault) as caught:
        armed.pumps.run(0, 1.0)
    assert "stop pump" in caught.value.fault.message
    assert caught.value.fault.kind is FaultKind.STUCK
    assert armed.pumps.running() is None
    assert armed.pumps.check().kind is FaultKind.STUCK


def test_controller_reset_is_noticed(armed):
    # A brown-out puts the chip back to sleep with the default prescaler.
    armed.chip.reset()
    assert armed.pumps.check().kind is FaultKind.IO
    with pytest.raises(HardwareFault):
        armed.pumps.run(0, 1.0)
    assert armed.chip.active() == {}
    armed.pumps.initialise()
    assert armed.pumps.run(0, 1.0).completed


def test_reinitialising_the_pumps_does_not_touch_the_stirrer_output():
    rig = Rig({"stirrer_output": "pca9685", "stirrer_pca_channel": 15})
    rig.pumps.initialise()
    rig.stirrer.initialise()
    rig.stirrer.on()
    rig.pumps.initialise()
    assert rig.chip.active() == {15: "on"}


def test_pulse_that_does_not_fit_is_refused_at_start():
    with pytest.raises(ValueError):
        Rig({"pump_frame_hz": 1000.0})


# Stirrer ----------------------------------------------------------------


def test_gpio_stirrer_claims_its_pin_only_at_initialisation(rig):
    assert 17 not in rig.gpio.outputs
    rig.stirrer.initialise()
    pin = rig.gpio.outputs[17]
    assert pin.levels[0] is False  # claimed at the off level
    rig.stirrer.on()
    assert pin.level is True and rig.stirrer.is_on()
    rig.stirrer.off()
    assert pin.level is False and not rig.stirrer.is_on()
    assert rig.stirrer.is_armed()
    assert rig.stirrer.check() is None


def test_active_low_stirrer_is_never_driven_on_by_accident():
    rig = Rig({"stirrer_active_high": False, "stirrer_gpio": 22})
    rig.stirrer.initialise()
    pin = rig.gpio.outputs[22]
    assert pin.levels == [True, True]
    rig.stirrer.on()
    assert pin.level is False
    rig.stirrer.safe_stop()
    assert pin.level is True


def test_stirrer_on_a_pca9685_output():
    rig = Rig({"stirrer_output": "pca9685", "stirrer_pca_channel": 15})
    rig.stirrer.initialise()
    assert rig.chip.active() == {}
    rig.stirrer.on()
    assert rig.chip.active() == {15: "on"}
    rig.stirrer.off()
    assert rig.chip.active() == {}
    rig.stirrer.on()
    rig.stirrer.safe_stop()
    assert rig.chip.active() == {} and not rig.stirrer.is_armed()


def test_stirrer_faults(rig):
    rig.gpio.missing = True
    with pytest.raises(HardwareFault) as caught:
        rig.stirrer.initialise()
    assert caught.value.fault.component is Component.STIRRER
    assert not rig.stirrer.is_armed()
    assert rig.stirrer.check() is not None

    rig.gpio.missing = False
    rig.stirrer.initialise()
    rig.gpio.outputs[17].fail = True
    with pytest.raises(HardwareFault):
        rig.stirrer.on()
    assert not rig.stirrer.is_on()
    rig.stirrer.safe_stop()  # never raises
    assert "could not be switched off" in rig.stirrer.check().message


def test_wiring_settings_are_checked():
    for bad in (
        {"stirrer_output": "relay"},
        {"stirrer_output": "pca9685", "stirrer_pca_channel": 2},
        {"pump_pwm_channels": [0, 1, 2, 3, 3]},
        {"pump_stop_trim_us": [0, 0]},
        {"display_rotation": 45},
        {"display_controller": "ili9341"},
    ):
        with pytest.raises(ConfigError):
            Settings().with_overrides({"wiring": bad})


# Emergency stop -----------------------------------------------------------


class EstopRig:
    def __init__(self, overrides: dict | None = None, level: bool = False) -> None:
        self.settings = Settings().with_overrides({"wiring": overrides or {}})
        self.gpio = FakeGpio()
        self.pin = FakeInput(self.settings.wiring.estop_gpio)
        self.pin.level = level
        self.gpio.inputs[self.pin.gpio] = self.pin
        self.estop = RealEmergencyStop(self.settings, self.gpio.open_input, poll=False)
        self.events: list[bool] = []
        self.unsubscribe = self.estop.subscribe(self.events.append)

    def samples(self, level: bool, count: int) -> None:
        self.pin.level = level
        for _ in range(count):
            self.estop.sample()


def test_closed_contact_reads_released_and_open_reads_pressed():
    # F60: the contact pulls the pin low; pressed or a broken wire lets the
    # pull-up win.
    rig = EstopRig()
    rig.estop.initialise()
    assert rig.pin.pull_up is True
    assert rig.estop.is_pressed() is False
    rig.pin.level = True
    assert rig.estop.is_pressed() is True
    assert rig.events == []  # not debounced yet


def test_press_and_release_are_reported_once_after_debouncing():
    rig = EstopRig()
    rig.estop.initialise()
    rig.samples(True, 2)
    assert rig.events == []
    rig.samples(True, 1)
    assert rig.events == [True]
    rig.samples(True, 10)
    assert rig.events == [True]
    rig.samples(False, 3)
    assert rig.events == [True, False]


def test_contact_bounce_is_ignored():
    rig = EstopRig()
    rig.estop.initialise()
    for level in (True, False, True, True, False, False, True, False):
        rig.samples(level, 1)
    assert rig.events == []


def test_button_already_pressed_at_start_is_reported():
    rig = EstopRig(level=True)
    rig.estop.initialise()
    assert rig.events == [True]
    assert rig.estop.is_pressed()


def test_unreadable_input_counts_as_pressed():
    rig = EstopRig()
    rig.estop.initialise()
    rig.pin.fail = True
    rig.estop.sample()
    assert rig.events == [True]
    with pytest.raises(HardwareFault) as caught:
        rig.estop.is_pressed()
    assert caught.value.fault.component is Component.ESTOP
    assert rig.estop.check().component is Component.ESTOP
    rig.pin.fail = False
    rig.samples(False, 3)
    assert rig.events == [True, False]
    assert rig.estop.check() is None


def test_missing_gpio_library_at_initialisation():
    rig = EstopRig()
    rig.gpio.missing = True
    with pytest.raises(HardwareFault) as caught:
        rig.estop.initialise()
    assert caught.value.fault.kind is FaultKind.MISSING
    assert rig.events == [True]
    assert rig.estop.check() is not None


def test_unsubscribe_and_failing_listener():
    rig = EstopRig()
    seen: list[bool] = []

    def broken(pressed: bool) -> None:
        raise RuntimeError("listener bug")

    rig.unsubscribe()
    rig.estop.subscribe(broken)
    rig.estop.subscribe(seen.append)
    rig.estop.initialise()
    rig.samples(True, 3)
    assert rig.events == [] and seen == [True]


def test_listeners_run_without_the_driver_lock():
    # The control layer's listener takes its own lock while another thread may
    # hold that lock and ask is_pressed(): the driver must not hold its lock
    # while it calls listeners.
    rig = EstopRig()
    free: list[bool] = []

    def listener(pressed: bool) -> None:
        def try_lock() -> None:
            got = rig.estop._lock.acquire(timeout=1.0)
            free.append(got)
            if got:
                rig.estop._lock.release()

        other = threading.Thread(target=try_lock)
        other.start()
        other.join()

    rig.estop.subscribe(listener)
    rig.estop.initialise()
    rig.samples(True, 3)
    rig.samples(False, 3)
    assert free == [True, True]


def test_inverted_wiring_is_a_setting():
    rig = EstopRig({"estop_pressed_is_high": False, "estop_pull_up": False})
    rig.estop.initialise()
    assert rig.pin.pull_up is False
    assert rig.estop.is_pressed() is True
    rig.pin.level = True
    assert rig.estop.is_pressed() is False


def test_the_poll_thread_reports_a_press():
    settings = Settings().with_overrides({"wiring": {"estop_poll_s": 0.001}})
    gpio = FakeGpio()
    estop = RealEmergencyStop(settings, gpio.open_input)
    events: list[bool] = []
    estop.subscribe(events.append)
    estop.initialise()
    gpio.inputs[27].level = True
    deadline = time.monotonic() + 2.0
    while not events and time.monotonic() < deadline:
        time.sleep(0.002)
    estop.close()
    assert events == [True]
    assert gpio.inputs[27].closed
