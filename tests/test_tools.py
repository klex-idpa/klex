"""The bring-up scripts in ``tools/`` against the device on fakes."""

from __future__ import annotations

import importlib
import sys
import threading
from pathlib import Path

import cv2
import pytest
from test_real_devices import Device

from klex.config import Settings

TOOLS = Path(__file__).resolve().parent.parent / "tools"


@pytest.fixture
def device(monkeypatch) -> Device:
    settings = Settings().with_overrides(
        {
            "sensor": {"atime": 0, "astep": 999},
            "wiring": {"pump_stop_hold_s": 0.0, "estop_poll_s": 0.001},
        }
    )
    for name in ("AFTER_RESET_S", "AFTER_SLEEP_OUT_S", "RESET_PULSE_S"):
        monkeypatch.setattr(f"klex.hal.real.display.{name}", 0.0)
    monkeypatch.syspath_prepend(str(TOOLS))
    device = Device(monkeypatch, settings)
    device.bus.sensor.light = {k: v // 10 for k, v in device.bus.sensor.light.items()}
    yield device
    device.hw.close()
    for name in list(sys.modules):
        if str(getattr(sys.modules[name], "__file__", "")).startswith(str(TOOLS)):
            del sys.modules[name]


def run(name: str, device: Device, *argv: str) -> int:
    return importlib.import_module(name).main(list(argv), hardware=device.hw)


def test_sensor_tool(device, capsys):
    assert run("sensortest", device, "--count", "3") == 0
    out = capsys.readouterr().out
    assert "Mittel" in out and "Dunkel" in out and "Farbsensor in Ordnung" in out
    assert not device.bus.sensor.led_on()


def test_sensor_tool_reports_a_missing_sensor(device, capsys):
    del device.bus.devices[0x39]
    assert run("sensortest", device) == 1
    assert "sensor: missing" in capsys.readouterr().err


def test_camera_tool_saves_a_picture(device, tmp_path, capsys):
    target = tmp_path / "bild.png"
    assert run("kameratest", device, str(target)) == 0
    saved = cv2.imread(str(target))
    assert saved.shape == (864, 1536, 3)
    assert saved[0, 0, 2] == 200  # red, stored by OpenCV as B, G, R
    out = capsys.readouterr().out
    assert "ExposureTime" in out and "Kamera in Ordnung" in out
    assert device.picamera2.instances[0].calls[-1] == "close"


def test_camera_tool_fails_when_the_settings_do_not_hold(device, capsys):
    device.picamera2.metadata_override = {"AnalogueGain": 4.0}
    assert run("kameratest", device) == 1
    assert "AnalogueGain" in capsys.readouterr().err


def test_display_tool_shows_pattern_and_all_states(device, capsys):
    assert run("displaytest", device, "--seconds", "0") == 0
    pictures = [data for command, data in device.panel.commands if command == 0x2C]
    assert len(pictures) == 1 + 1 + 11 + 2  # black, pattern, states, abort, idle
    assert bytes(pictures[1][240 * 2 * 10 + 20 : 240 * 2 * 10 + 22]) == b"\xf8\x00"  # red bar
    assert "Korrigieren" in capsys.readouterr().out
    assert device.gpio.outputs[18].level is False  # backlight off again


def test_estop_tool_reports_changes(device, capsys):
    threading.Timer(0.05, lambda: setattr(device.gpio.inputs[27], "level", True)).start()
    assert run("notaustest", device, "--seconds", "0.3") == 0
    out = capsys.readouterr().out
    assert "jetzt: entriegelt" in out and "GEDRÜCKT" in out and "1 Wechsel" in out


def test_stirrer_tool_ends_with_the_stirrer_off(device, capsys):
    assert run("ruehrertest", device, "--seconds", "0.01", "--repeat", "2") == 0
    assert device.gpio.outputs[17].levels.count(True) == 2
    assert device.gpio.outputs[17].level is False
    assert run("ruehrertest", device, "--seconds", "0") == 2


def test_pump_bank_tool_runs_every_pump_once(device, capsys):
    assert run("pumpenbanktest", device, "--seconds", "0.01") == 0
    started = [c for c, state in device.bus.pca.history if state not in ("off", "on")]
    assert started == [0, 1, 2, 3, 4]
    assert device.bus.pca.active() == {}
    assert run("pumpenbanktest", device, "--channel", "7") == 2


def test_estop_tool_does_not_count_the_state_at_start(device, capsys):
    # On the real Pi, with nothing wired, the input reads high from the start:
    # "pressed", but not a change, and printed once.
    device.gpio.open_input(27, True).level = True
    assert run("notaustest", device, "--seconds", "0.05") == 0
    out = capsys.readouterr().out
    assert "jetzt: GEDRÜCKT" in out and "0 Wechsel" in out
    assert out.count("GEDRÜCKT") == 1
