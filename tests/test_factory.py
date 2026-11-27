from __future__ import annotations

import subprocess
import sys

import pytest

from klex.control import State
from klex.hal import Clock, Hardware, SystemClock, create_hardware, hardware_mode
from klex.hal import factory as factory_module
from klex.hal.sim import SimHardware


def test_default_is_simulation_off_the_pi(monkeypatch):
    monkeypatch.delenv("KLEX_HW", raising=False)
    monkeypatch.setattr(factory_module, "running_on_pi", lambda: False)
    assert hardware_mode() == "sim"
    hw = create_hardware()
    assert isinstance(hw, SimHardware) and isinstance(hw, Hardware)
    assert hw.simulated
    assert isinstance(hw.clock, Clock)


def test_default_is_real_on_the_pi(monkeypatch):
    monkeypatch.delenv("KLEX_HW", raising=False)
    monkeypatch.setattr(factory_module, "running_on_pi", lambda: True)
    assert hardware_mode() == "real"


def test_environment_selects_the_device(monkeypatch):
    monkeypatch.setenv("KLEX_HW", " SIM ")
    assert hardware_mode() == "sim"
    monkeypatch.setenv("KLEX_HW", "real")
    assert hardware_mode() == "real"
    # The real device is built without touching hardware (F06); what is
    # missing shows up as faults at initialise(), see test_real_devices.py.
    hw = create_hardware()
    assert isinstance(hw, Hardware) and not hw.simulated
    hw.close()
    monkeypatch.setenv("KLEX_HW", "fake")
    with pytest.raises(ValueError):
        hardware_mode()


def test_sim_speed_from_environment(monkeypatch):
    monkeypatch.setenv("KLEX_HW", "sim")
    monkeypatch.setenv("KLEX_SIM_SPEED", "20")
    assert create_hardware().world.config.speed == 20.0


def test_system_clock():
    import threading

    clock = SystemClock()
    assert isinstance(clock, Clock)
    t0 = clock.now()
    assert clock.sleep(0.01) is True
    assert clock.now() - t0 >= 0.01
    cancel = threading.Event()
    cancel.set()
    assert clock.sleep(5.0, cancel) is False
    assert clock.wall().tzinfo is not None


def test_no_hardware_library_is_loaded_in_simulation():
    code = (
        "import sys\n"
        "import klex.api.db, klex.color, klex.control, klex.hal, klex.hal.sim, klex.vision\n"
        "from klex.hal import create_hardware\n"
        "create_hardware(mode='sim').initialise()\n"
        "bad = {'picamera2', 'smbus2', 'RPi', 'gpiozero', 'lgpio', 'spidev', 'board'}\n"
        "bad.add('klex.hal.real')\n"
        "print(sorted(bad & set(sys.modules)))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True,
        env={"PATH": "/usr/bin:/bin", "KLEX_HW": "sim"},
    )  # fmt: skip
    assert result.stdout.strip() == "[]"


def test_state_names_are_the_german_ones():
    # F03
    assert [s.value for s in State] == [
        "Leerlauf", "Erfassen", "Auswahl", "Rezept", "Dosieren", "Rühren",
        "Messen", "Bewerten", "Korrigieren", "Fertig", "Abbruch",
    ]  # fmt: skip


def test_demo_runs(capsys):
    from klex.hal.sim import demo

    assert demo.main(["demo", "#7d6b3a"]) == 0
    out = capsys.readouterr().out
    assert "Durchgang 1/6" in out and "Ende:" in out
    assert demo.main(["demo", "#ff0000"]) == 0
    assert "nicht erreichbar" in capsys.readouterr().out
