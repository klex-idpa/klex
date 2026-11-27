"""Real sensor, camera, display and the assembled device against fakes.

F04, F06, F10, F40, F60 to F63 for ``klex.hal.real``.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import threading

import numpy as np
import pytest
from fakes_real import FakeGpio, FakeI2C, FakePanel, make_fake_picamera2

import klex.hal.real as real
from klex.config import Settings
from klex.hal import (
    Component,
    DisplayStatus,
    FaultKind,
    Hardware,
    HardwareFault,
    SafetyViolation,
    create_hardware,
)
from klex.hal.real import render
from klex.hal.real.bus import SharedI2C
from klex.hal.real.camera import RealCamera, fix_tuning
from klex.hal.real.display import RealStatusDisplay
from klex.hal.real.sensor import RealColourSensor, led_drive_for
from klex.hal.sim.clock import SimClock
from klex.vision.capture import capture_controls

# Two tests use the real import path of the hardware libraries. Where those
# are installed (on the Pi) they would open the real buses, so they are skipped.
_HW_LIBRARIES = ("picamera2", "smbus2", "gpiozero", "spidev")
no_hardware_libraries = pytest.mark.skipif(
    any(importlib.util.find_spec(name) is not None for name in _HW_LIBRARIES),
    reason="hardware libraries are installed, this test would touch the real device",
)

# Sensor -------------------------------------------------------------------


class SensorRig:
    def __init__(self, overrides: dict | None = None, bus: FakeI2C | None = None) -> None:
        self.settings = Settings().with_overrides({"sensor": overrides or {}})
        self.bus = bus or FakeI2C()
        self.clock = SimClock()
        self.i2c = SharedI2C(1, lambda number: self.bus)
        self.sensor = RealColourSensor(self.settings, self.i2c, self.clock)

    @property
    def chip(self):
        return self.bus.sensor


@pytest.fixture
def sensor_rig() -> SensorRig:
    rig = SensorRig()
    rig.sensor.initialise()
    return rig


def test_sensor_initialise_writes_the_fixed_settings(sensor_rig):
    chip = sensor_rig.chip
    assert chip.high[0x80] == 0x01  # powered, not measuring
    assert chip.high[0x81] == 29 and chip.astep() == 599
    assert chip.high[0xAA] == 4  # gain 8x
    assert chip.high[0xA9] == 0x00  # back in the upper register bank
    assert not chip.led_on() and not sensor_rig.sensor.led_is_on()
    assert sensor_rig.sensor.integration_s == pytest.approx(0.050, rel=0.01)
    assert sensor_rig.sensor.full_scale == 18000
    assert sensor_rig.sensor.check() is None


def test_sensor_reads_all_eight_channels_in_order(sensor_rig):
    sensor_rig.sensor.set_led(True)
    assert sensor_rig.chip.low[0x74] == 0x80 | 4  # LED on at 12 mA
    reading = sensor_rig.sensor.read()
    assert reading.spectral == (1100, 1200, 1300, 1400, 1500, 1600, 1700, 1800)
    assert reading.clear == 5000 and reading.nir == 700
    assert reading.led_on is True
    assert sensor_rig.chip.measurements == 2  # two SMUX halves
    assert sensor_rig.chip.high[0x80] == 0x01  # measurement switched off again
    # One reading takes two integrations of 50 ms.
    assert 0.1 <= sensor_rig.clock.now() < 0.2


def test_sensor_dark_reading_with_the_led_off(sensor_rig):
    sensor_rig.sensor.set_led(True)
    sensor_rig.sensor.set_led(False)
    reading = sensor_rig.sensor.read()
    assert reading.led_on is False
    assert set(reading.spectral) == {12}


def test_clear_and_nir_are_averaged_over_both_halves(sensor_rig):
    sensor_rig.sensor.set_led(True)
    chip = sensor_rig.chip
    original = chip._adc_values
    calls = []

    def drifting():
        calls.append(1)
        chip.light["CLEAR"] = 5000 if len(calls) == 1 else 5200
        return original()

    chip._adc_values = drifting
    assert sensor_rig.sensor.read().clear == 5100


def test_sensor_saturation_is_a_fault(sensor_rig):
    sensor_rig.sensor.set_led(True)
    sensor_rig.chip.light["F6"] = 40000  # above the full scale of 18000
    with pytest.raises(HardwareFault) as caught:
        sensor_rig.sensor.read()
    assert caught.value.fault.component is Component.SENSOR
    assert caught.value.fault.kind is FaultKind.IO
    assert "saturated" in caught.value.fault.message
    sensor_rig.chip.light["F6"] = 1600
    sensor_rig.chip.status_saturated = True  # the chip's own flag
    with pytest.raises(HardwareFault):
        sensor_rig.sensor.read()
    sensor_rig.chip.status_saturated = False
    assert sensor_rig.sensor.read().spectral[5] == 1600


def test_sensor_timeout_takes_the_configured_time(sensor_rig):
    sensor_rig.chip.never_valid = True
    start = sensor_rig.clock.now()
    with pytest.raises(HardwareFault) as caught:
        sensor_rig.sensor.read()
    assert caught.value.fault.kind is FaultKind.TIMEOUT
    waited = sensor_rig.clock.now() - start
    assert waited == pytest.approx(sensor_rig.settings.sensor.timeout_s + 0.05, abs=0.02)
    assert sensor_rig.chip.high[0x80] == 0x01


def test_sensor_missing_or_wrong_chip():
    rig = SensorRig(bus=FakeI2C(sensor=False))
    with pytest.raises(HardwareFault) as caught:
        rig.sensor.initialise()
    assert caught.value.fault.kind is FaultKind.MISSING
    assert rig.sensor.check().kind is FaultKind.MISSING
    with pytest.raises(SafetyViolation):
        rig.sensor.read()

    rig = SensorRig()
    rig.chip.chip_id = 0x44
    with pytest.raises(HardwareFault) as caught:
        rig.sensor.initialise()
    assert caught.value.fault.kind is FaultKind.IO


def test_sensor_unplugged_during_operation(sensor_rig):
    sensor_rig.bus.dead = True
    with pytest.raises(HardwareFault) as caught:
        sensor_rig.sensor.read()
    assert caught.value.fault.kind is FaultKind.MISSING
    with pytest.raises(HardwareFault):
        sensor_rig.sensor.set_led(True)
    assert sensor_rig.sensor.check().kind is FaultKind.MISSING
    sensor_rig.bus.dead = False
    assert sensor_rig.sensor.check() is None
    assert sensor_rig.sensor.read().clear == 12


def test_sensor_needs_initialisation_and_valid_settings():
    rig = SensorRig()
    with pytest.raises(SafetyViolation):
        rig.sensor.read()
    with pytest.raises(SafetyViolation):
        rig.sensor.set_led(True)
    with pytest.raises(ValueError):
        SensorRig({"gain": 3})
    with pytest.raises(ValueError):
        SensorRig({"led_current_ma": 2})
    assert led_drive_for(4) == 0 and led_drive_for(258) == 127


def test_sensor_close_switches_the_led_off(sensor_rig):
    sensor_rig.sensor.set_led(True)
    sensor_rig.sensor.close()
    assert not sensor_rig.chip.led_on()
    assert sensor_rig.chip.high[0x80] == 0x00
    with pytest.raises(SafetyViolation):
        sensor_rig.sensor.read()


# Camera -------------------------------------------------------------------


@pytest.fixture
def settings() -> Settings:
    return Settings()


def test_camera_applies_the_fixed_settings_before_the_first_frame(settings):
    fake = make_fake_picamera2(settings)
    camera = RealCamera(settings, lambda: fake)
    camera.initialise()
    cam = fake.instances[0]
    assert cam.calls[:4] == ["create_still_configuration", "configure", "set_controls", "start"]
    assert cam.config == {"main": {"size": (1536, 864), "format": "BGR888"}}
    assert cam.controls == capture_controls(settings.camera)
    assert cam.controls["AeEnable"] is False and cam.controls["AwbEnable"] is False
    # The adaptive parts of the tuning are off, the rest is untouched.
    assert fake.tuning_name == "imx708.json"
    assert fake.find_tuning_algo(cam.tuning, "rpi.contrast")["ce_enable"] == 0
    assert fake.find_tuning_algo(cam.tuning, "rpi.alsc") == {"n_iter": 0, "omega": 1.3}
    assert cam.frames == settings.camera.settle_frames
    assert camera.check() is None


def test_camera_capture_returns_an_rgb_frame(settings):
    fake = make_fake_picamera2(settings)
    camera = RealCamera(settings, lambda: fake)
    camera.initialise()
    frame = camera.capture()
    assert frame.shape == (864, 1536, 3) and frame.dtype == np.uint8
    assert frame[0, 0, 0] == 200  # red comes first
    assert frame.flags["C_CONTIGUOUS"] and frame.flags["OWNDATA"]
    assert camera.capture()[0, 0, 2] == frame[0, 0, 2] + 1  # a new frame each time


def test_camera_missing(settings):
    fake = make_fake_picamera2(settings, cameras=0)
    camera = RealCamera(settings, lambda: fake)
    with pytest.raises(HardwareFault) as caught:
        camera.initialise()
    assert caught.value.fault.component is Component.CAMERA
    assert caught.value.fault.kind is FaultKind.MISSING
    assert fake.instances == []
    assert camera.check().kind is FaultKind.MISSING
    with pytest.raises(SafetyViolation):
        camera.capture()


@no_hardware_libraries
def test_camera_library_missing_is_a_fault(settings):
    # No backend given: the driver tries to import picamera2, which is not
    # installed off the Pi.
    camera = RealCamera(settings)
    with pytest.raises(HardwareFault) as caught:
        camera.initialise()
    assert caught.value.fault.kind is FaultKind.MISSING
    assert camera.check().kind is FaultKind.MISSING


def test_camera_that_does_not_hold_the_settings_is_a_fault(settings):
    fake = make_fake_picamera2(settings)
    fake.metadata_override = {"ExposureTime": 33000}  # automatic exposure still active
    camera = RealCamera(settings, lambda: fake)
    with pytest.raises(HardwareFault) as caught:
        camera.initialise()
    assert caught.value.fault.kind is FaultKind.IO
    assert "ExposureTime" in caught.value.fault.message
    assert fake.instances[0].calls[-2:] == ["stop", "close"]
    with pytest.raises(SafetyViolation):
        camera.capture()


def test_camera_timeout(settings):
    fake = make_fake_picamera2(settings)
    camera = RealCamera(settings, lambda: fake)
    camera.initialise()
    fake.hang = True
    with pytest.raises(HardwareFault) as caught:
        camera.capture()
    assert caught.value.fault.kind is FaultKind.TIMEOUT
    assert camera.check().kind is FaultKind.TIMEOUT
    fake.hang = False
    assert camera.check() is None


def test_camera_tuning_without_the_adaptive_keys_is_refused(settings):
    fake = make_fake_picamera2(settings)
    fake.tuning = {"version": 2.0, "algorithms": [{"rpi.contrast": {"ce_enable": 1}}]}
    camera = RealCamera(settings, lambda: fake)
    with pytest.raises(HardwareFault) as caught:
        camera.initialise()
    assert "rpi.alsc.n_iter" in caught.value.fault.message
    assert fix_tuning({"rpi.contrast": {}, "rpi.alsc": {}}, lambda t, name: t[name]) == []


def test_camera_reinitialise_and_close_release_the_camera(settings):
    fake = make_fake_picamera2(settings)
    camera = RealCamera(settings, lambda: fake)
    camera.initialise()
    camera.initialise()
    assert fake.instances[0].calls[-2:] == ["stop", "close"]
    camera.close()
    assert fake.instances[1].calls[-2:] == ["stop", "close"]
    with pytest.raises(SafetyViolation):
        camera.capture()


# Display ------------------------------------------------------------------


class DisplayRig:
    def __init__(self, overrides: dict | None = None) -> None:
        self.settings = Settings().with_overrides({"wiring": overrides or {}})
        self.gpio = FakeGpio()
        self.panel = FakePanel(self.gpio, self.settings.wiring.display_dc_gpio)
        self.clock = SimClock()
        self.display = RealStatusDisplay(
            self.settings, self.clock, self.panel.open_spi, self.gpio.open_output
        )


def test_display_start_sequence():
    rig = DisplayRig()
    rig.display.initialise()
    assert rig.panel.opened == (0, 0, 0, 16_000_000)
    names = rig.panel.names()
    # reset, sleep out, 16 bit colour, scan direction, inversion, normal mode,
    # a black picture, and only then display on.
    assert names == [0x01, 0x11, 0x3A, 0x36, 0x21, 0x13, 0x2A, 0x2B, 0x2C, 0x29]
    assert rig.panel.last(0x3A) == b"\x55"
    assert rig.panel.last(0x2C) == bytes(240 * 240 * 2)
    assert rig.gpio.outputs[24].levels[-3:] == [True, False, True]  # reset pulse
    assert rig.gpio.outputs[18].levels == [False, True]  # backlight on at the end
    assert rig.clock.now() >= 0.12 + 0.15  # data sheet waiting times
    assert rig.display.check() is None


def test_display_shows_the_rendered_status():
    rig = DisplayRig()
    rig.display.initialise()
    status = DisplayStatus("Messen", round=3, max_rounds=6, delta_e=4.2)
    rig.display.show(status)
    assert rig.panel.last(0x2A) == bytes([0, 0, 0, 239])
    assert rig.panel.last(0x2B) == bytes([0, 0, 0, 239])
    assert rig.panel.last(0x2C) == render.to_rgb565(render.render_status(status))
    assert rig.display.current == status


def test_display_rotation_offsets_and_options():
    rig = DisplayRig(
        {
            "display_rotation": 90,
            "display_y_offset": 80,
            "display_invert": False,
            "display_spi_mode": 3,
            "display_backlight_active_high": False,
        }
    )
    rig.display.initialise()
    assert rig.panel.opened[2] == 3
    assert 0x20 in rig.panel.names() and 0x21 not in rig.panel.names()
    assert rig.gpio.outputs[18].levels == [True, False]
    status = DisplayStatus("Fertig", delta_e=1.9)
    rig.display.show(status)
    assert rig.panel.last(0x2B) == bytes([0, 80, 319 >> 8, 319 & 0xFF])
    turned = np.rot90(render.render_status(status), k=1)
    assert rig.panel.last(0x2C) == render.to_rgb565(turned)


def test_display_faults():
    rig = DisplayRig()
    with pytest.raises(SafetyViolation):
        rig.display.show(DisplayStatus("Leerlauf"))
    rig.panel.missing = True
    with pytest.raises(HardwareFault) as caught:
        rig.display.initialise()
    assert caught.value.fault.component is Component.DISPLAY
    assert caught.value.fault.kind is FaultKind.MISSING
    assert rig.display.check() is not None

    rig.panel.missing = False
    rig.display.initialise()
    assert rig.display.check() is None
    rig.panel.fail = True
    with pytest.raises(HardwareFault):
        rig.display.show(DisplayStatus("Leerlauf"))
    assert rig.display.check().component is Component.DISPLAY
    rig.panel.fail = False
    rig.display.show(DisplayStatus("Leerlauf"))
    assert rig.display.check() is None


def test_display_close_switches_the_backlight_off():
    rig = DisplayRig()
    rig.display.initialise()
    rig.display.close()
    assert rig.gpio.outputs[18].level is False
    assert rig.panel.names()[-1] == 0x28
    assert rig.panel.closed and rig.gpio.outputs[25].closed


# Picture --------------------------------------------------------------------


def test_rgb565_packing():
    image = np.array([[[255, 0, 0], [0, 255, 0], [0, 0, 255], [255, 255, 255]]], dtype=np.uint8)
    assert render.to_rgb565(image) == bytes([0xF8, 0x00, 0x07, 0xE0, 0x00, 0x1F, 0xFF, 0xFF])


def _lit(image: np.ndarray) -> np.ndarray:
    return image.max(axis=2) > 60


def test_status_picture_shows_state_round_delta_e_and_reason():
    # F04
    idle = render.render_status(DisplayStatus("Leerlauf"))
    assert idle.shape == (240, 240, 3) and idle.dtype == np.uint8
    assert _lit(idle)[:70].sum() > 800  # a large state name
    assert _lit(idle)[90:].sum() == 0

    measuring = render.render_status(DisplayStatus("Messen", round=3, max_rounds=6, delta_e=4.2))
    assert _lit(measuring)[90:170].sum() > 300
    other_round = render.render_status(DisplayStatus("Messen", round=4, max_rounds=6, delta_e=4.2))
    assert (measuring != other_round).any()

    abort = render.render_status(DisplayStatus("Abbruch", reason="Not-Aus betätigt"))
    assert _red(abort)[:70].sum() > 500 and _red(abort)[90:].sum() > 100


def _red(image: np.ndarray) -> np.ndarray:
    return (image[..., 0] > 200) & (image[..., 1] < 120)


def test_only_abort_is_drawn_in_the_alert_colour():
    # "Fertig" carries a reason too (target reached): that is no alarm.
    done = render.render_status(DisplayStatus("Fertig", delta_e=1.8, reason="Zielfarbe erreicht"))
    assert not _red(done).any()
    assert _lit(done)[150:].sum() > 100  # the reason is shown, in the normal colour
    for state in ("Leerlauf", "Dosieren", "Korrigieren", "Fertig"):
        assert not _red(render.render_status(DisplayStatus(state, reason="Hinweis"))).any()
    # A fault ends in Abbruch as well (F63) and is drawn as an alarm.
    fault = render.render_status(DisplayStatus("Abbruch", reason="Störung: Farbsensor fehlt"))
    assert _red(fault)[:70].sum() > 500 and _red(fault)[90:].sum() > 100


def test_abort_state_name_matches_the_control_layer():
    from klex.control import State

    assert State.ABORT.value == render.ABORT_STATE


def test_long_texts_stay_inside_the_picture():
    for size in ((240, 240), (320, 240), (240, 135)):
        image = render.render_status(
            DisplayStatus(
                "Korrigieren",
                round=6,
                max_rounds=6,
                delta_e=12.34,
                reason="Störung: Farbsensor antwortet nicht, Zeitüberschreitung nach 2 s. " * 4,
            ),
            *size,
        )
        assert image.shape == (size[1], size[0], 3)
        lit = _lit(image)
        assert lit.any()
        # Nothing is drawn into the outermost columns: no text is cut off.
        assert not lit[:, :3].any() and not lit[:, -3:].any()


@pytest.mark.parametrize("native", [True, False])
def test_umlauts_are_drawn_with_and_without_font_support(monkeypatch, native):
    monkeypatch.setattr(render, "_draws_umlauts", lambda: native)
    with_dots = np.zeros((60, 240, 3), np.uint8)
    without = np.zeros((60, 240, 3), np.uint8)
    render.draw_text(with_dots, "Rühren", 5, 50, 1.4, (255, 255, 255), 2)
    render.draw_text(without, "Ruhren", 5, 50, 1.4, (255, 255, 255), 2)
    extra = _lit(with_dots) & ~_lit(without)
    rows = np.nonzero(extra.any(axis=1))[0]
    assert extra.sum() > 8
    assert rows.max() < 30  # the dots sit above the letters
    assert render.text_width("Rühren", 1.4, 2) == pytest.approx(
        render.text_width("Ruhren", 1.4, 2), abs=2
    )


# Whole device ---------------------------------------------------------------


class Device:
    """The real device with every bus and pin replaced by a fake."""

    def __init__(self, monkeypatch, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        self.bus = FakeI2C()
        self.gpio = FakeGpio()
        self.panel = FakePanel(self.gpio, self.settings.wiring.display_dc_gpio)
        self.picamera2 = make_fake_picamera2(self.settings)
        self.opened: list[str] = []
        monkeypatch.setattr("klex.hal.real.bus.open_i2c", self._open_i2c)
        monkeypatch.setattr("klex.hal.real.stirrer.open_output", self._open_output)
        monkeypatch.setattr("klex.hal.real.display.open_output", self._open_output)
        monkeypatch.setattr("klex.hal.real.display.open_spi", self._open_spi)
        monkeypatch.setattr("klex.hal.real.estop.open_input", self._open_input)
        monkeypatch.setattr("klex.hal.real.camera._picamera2_class", lambda: self.picamera2)
        self.hw = real.create_real_hardware(self.settings)

    def _open_i2c(self, number):
        self.opened.append("i2c")
        return self.bus

    def _open_output(self, gpio, initial):
        self.opened.append(f"out{gpio}")
        return self.gpio.open_output(gpio, initial)

    def _open_input(self, gpio, pull_up):
        self.opened.append(f"in{gpio}")
        return self.gpio.open_input(gpio, pull_up)

    def _open_spi(self, *args):
        self.opened.append("spi")
        return self.panel.open_spi(*args)

    def press(self, pressed: bool = True) -> None:
        self.gpio.inputs[27].level = pressed
        for _ in range(3):
            self.hw.estop.sample()


@pytest.fixture
def device(monkeypatch) -> Device:
    # Short waits so that the real clock of the device costs no test time.
    settings = Settings().with_overrides(
        {
            "sensor": {"atime": 0, "astep": 99},
            "wiring": {"pump_stop_hold_s": 0.0, "estop_poll_s": 0.001},
        }
    )
    monkeypatch.setattr("klex.hal.real.display.AFTER_RESET_S", 0.0)
    monkeypatch.setattr("klex.hal.real.display.AFTER_SLEEP_OUT_S", 0.0)
    monkeypatch.setattr("klex.hal.real.display.RESET_PULSE_S", 0.0)
    device = Device(monkeypatch, settings)
    yield device
    device.hw.close()


def test_creating_the_device_opens_nothing(device):
    # F06: no bus, no pin and no camera before initialise().
    assert isinstance(device.hw, Hardware) and not device.hw.simulated
    assert device.opened == []
    assert device.picamera2.instances == []
    assert not device.hw.pumps.is_armed() and not device.hw.stirrer.is_armed()
    device.hw.safe_stop()
    assert device.opened == []


def test_factory_builds_the_real_device(device, monkeypatch):
    monkeypatch.setenv("KLEX_HW", "real")
    hw = create_hardware(device.settings)
    assert not hw.simulated
    assert type(hw.pumps).__name__ == "RealPumpBank"
    hw.close()


def test_complete_device_initialises_and_runs(device):
    hw = device.hw
    assert hw.initialise() == []
    assert hw.check() == []
    assert hw.pumps.is_armed() and hw.stirrer.is_armed()
    assert device.bus.pca.active() == {}
    assert device.gpio.outputs[17].level is False

    run = hw.pumps.run(1, 0.02)
    assert run.completed and run.actual_s == pytest.approx(0.02, abs=0.02)
    hw.stirrer.on()
    hw.sensor.set_led(True)
    # Dim light: the short test integration has a full scale of only 100.
    device.bus.sensor.light = dict.fromkeys(device.bus.sensor.light, 40)
    assert hw.sensor.read().spectral == (40,) * 8
    assert hw.camera.capture().shape == (864, 1536, 3)
    hw.display.show(DisplayStatus("Rühren", round=1, max_rounds=6))
    hw.stirrer.off()
    assert hw.check() == []


def test_emergency_stop_switches_everything_off_and_nothing_restarts(device):
    # F60 to F62, T11
    hw = device.hw
    hw.initialise()
    presses: list[bool] = []
    hw.estop.subscribe(presses.append)
    hw.stirrer.on()
    threading.Timer(0.05, device.press).start()
    run = hw.pumps.run(0, 5.0)

    assert presses == [True]
    assert not run.completed and run.actual_s < 1.0
    assert device.bus.pca.active() == {}
    assert device.gpio.outputs[17].level is False
    assert not hw.pumps.is_armed() and not hw.stirrer.is_armed()

    device.press(False)
    assert presses == [True, False]
    with pytest.raises(SafetyViolation):
        hw.pumps.run(0, 0.01)
    with pytest.raises(SafetyViolation):
        hw.stirrer.on()
    assert device.bus.pca.active() == {}

    assert hw.initialise() == []  # the user acknowledged
    assert hw.pumps.run(0, 0.01).completed


def test_initialise_does_not_arm_while_the_button_is_pressed(device):
    device.gpio.open_input(27, True).level = True
    assert device.hw.initialise() == []
    assert not device.hw.pumps.is_armed() and not device.hw.stirrer.is_armed()


def test_absent_components_are_faults_and_the_rest_works(device):
    # F63, T12: sensor unplugged and no camera, the device still starts.
    del device.bus.devices[0x39]
    device.picamera2.info = []
    faults = device.hw.initialise()
    assert {(f.component, f.kind) for f in faults} == {
        (Component.SENSOR, FaultKind.MISSING),
        (Component.CAMERA, FaultKind.MISSING),
    }
    assert {f.component for f in device.hw.check()} == {Component.SENSOR, Component.CAMERA}
    assert device.hw.pumps.run(0, 0.01).completed
    with pytest.raises(SafetyViolation):
        device.hw.sensor.read()


@no_hardware_libraries
def test_start_without_any_hardware_reports_six_faults():
    # The libraries exist nowhere but on the Pi: this is the real import path.
    hw = real.create_real_hardware(Settings())
    faults = hw.initialise()
    assert {f.component for f in faults} == set(Component)
    assert all(f.kind is FaultKind.MISSING for f in faults)
    assert not hw.pumps.is_armed() and not hw.stirrer.is_armed()
    assert {f.component for f in hw.check()} == set(Component)
    hw.safe_stop()
    hw.close()


def test_close_leaves_everything_off(device):
    hw = device.hw
    hw.initialise()
    hw.stirrer.on()
    hw.sensor.set_led(True)
    hw.close()
    assert device.gpio.outputs[17].level is False
    assert device.bus.pca.active() == {}
    assert not device.bus.sensor.led_on()
    assert device.bus.closed
    assert device.picamera2.instances[0].calls[-1] == "close"
    with pytest.raises(SafetyViolation):
        hw.pumps.run(0, 0.01)


def test_importing_the_real_package_loads_no_hardware_library():
    code = (
        "import sys\n"
        "import klex.hal.real\n"
        "from klex.config import Settings\n"
        "klex.hal.real.create_real_hardware(Settings())\n"
        "bad = {'picamera2', 'libcamera', 'smbus2', 'smbus', 'RPi', 'gpiozero', 'lgpio'}\n"
        "bad.add('spidev')\n"
        "print(sorted(bad & set(sys.modules)))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True,
        env={"PATH": "/usr/bin:/bin"},
    )  # fmt: skip
    assert result.stdout.strip() == "[]"
