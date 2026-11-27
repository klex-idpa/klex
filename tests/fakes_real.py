"""Fake buses, pins and camera for the tests of ``klex.hal.real``.

The fakes model the chips from their data sheets, not from the drivers: the
PCA9685 refuses a prescaler write while awake, the AS7341 routes photodiodes
to ADCs by decoding the SMUX bytes, the display sorts SPI bytes into commands
and data by the level of the DC pin.
"""

from __future__ import annotations

import copy
from typing import ClassVar

import numpy as np

PCA_ADDRESS = 0x40
AS7341_ADDRESS = 0x39


class FakePca9685:
    """Register model of the PCA9685 (NXP data sheet, tables 4 to 8)."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """Power-on state: asleep, 200 Hz, every output full off."""
        self.reg = {0x00: 0x11, 0x01: 0x04, 0xFE: 0x1E}
        for channel in range(16):
            self.reg.update({6 + 4 * channel + i: v for i, v in enumerate((0, 0, 0, 0x10))})
        self.history: list[tuple[int, object]] = []

    def read(self, register: int) -> int:
        return self.reg.get(register, 0)

    def write(self, register: int, value: int) -> None:
        if register == 0xFE:
            if self.reg[0x00] & 0x10:
                self.reg[0xFE] = value
            return  # blocked while the oscillator runs
        if register == 0xFD:
            for channel in range(16):
                self.reg[6 + 4 * channel + 3] = value
            return
        self.reg[register] = value
        if 6 <= register < 70 and (register - 6) % 4 == 3:
            channel = (register - 6) // 4
            self.history.append((channel, self.output(channel)))

    def frame_us(self) -> float:
        return 1_000_000 * 4096 * (self.reg[0xFE] + 1) / 25_000_000

    def output(self, channel: int) -> object:
        """``"off"``, ``"on"`` or the pulse width in microseconds."""
        on_l, on_h, off_l, off_h = (self.reg[6 + 4 * channel + i] for i in range(4))
        if off_h & 0x10 or self.reg[0x00] & 0x10:
            return "off"
        if on_h & 0x10:
            return "on"
        ticks = ((off_h << 8) | off_l) - ((on_h << 8) | on_l)
        return round(ticks * self.frame_us() / 4096)

    def active(self) -> dict[int, object]:
        return {c: self.output(c) for c in range(16) if self.output(c) != "off"}


# Photodiode to SMUX position (byte, high nibble?), ams application note
# AN000666 as quoted in the Adafruit driver comments. Every colour has a left
# and a right photodiode.
_SMUX_PIXELS = {
    "F1": ((0x01, False), (0x10, False)),
    "F2": ((0x05, False), (0x0C, True)),
    "F3": ((0x00, True), (0x0F, True)),
    "F4": ((0x05, True), (0x0D, False)),
    "F5": ((0x06, True), (0x09, True)),
    "F6": ((0x04, False), (0x0E, True)),
    "F7": ((0x07, False), (0x0A, False)),
    "F8": ((0x03, True), (0x0E, False)),
    "CLEAR": ((0x08, True), (0x11, True)),
    "NIR": ((0x13, False),),
}


class FakeAs7341:
    """Register model of the AS7341 (ams data sheet DS000504)."""

    def __init__(self) -> None:
        self.chip_id = 0x24
        self.high = {0x80: 0x00, 0x81: 0x00, 0xA9: 0x00, 0xAA: 0x09, 0xAF: 0x10, 0xCA: 0xE7}
        self.high[0xCB] = 0x03
        self.low: dict[int, int] = {0x70: 0x00, 0x74: 0x04}
        self.smux_ram = [0] * 20
        self.smux_chain = [0] * 20
        self.smux_polls = 2
        self.valid_polls = 2
        self.never_valid = False
        self.status_saturated = False
        self._smux_left = 0
        self._valid_left = 0
        self._latched = [0] * 6
        # Counts each photodiode pair delivers with the LED on, and in the dark.
        self.light = {
            "F1": 1100, "F2": 1200, "F3": 1300, "F4": 1400, "F5": 1500,
            "F6": 1600, "F7": 1700, "F8": 1800, "CLEAR": 5000, "NIR": 700,
        }  # fmt: skip
        self.dark = 12
        self.measurements = 0

    def led_on(self) -> bool:
        return bool(self.low[0x70] & 0x08 and self.low[0x74] & 0x80)

    def _adc_values(self) -> list[int]:
        values = [0.0] * 6
        for name, positions in _SMUX_PIXELS.items():
            level = self.light[name] if self.led_on() else self.dark
            for byte, high_nibble in positions:
                nibble = (
                    (self.smux_chain[byte] >> 4) if high_nibble else self.smux_chain[byte] & 0xF
                )
                if nibble:
                    values[nibble - 1] += level / len(positions)
        full_scale = min((self.high[0x81] + 1) * (self.astep() + 1), 65535)
        return [min(round(v), full_scale) for v in values]

    def astep(self) -> int:
        return self.high[0xCA] | (self.high[0xCB] << 8)

    def _bank_low(self) -> bool:
        return bool(self.high[0xA9] & 0x10)

    def read(self, register: int) -> int:
        if register < 0x80:
            return self.low.get(register, 0) if self._bank_low() else 0
        if register == 0x92:
            return self.chip_id
        if register == 0x80:
            if self.high[0x80] & 0x10:
                self._smux_left -= 1
                if self._smux_left <= 0:
                    self.high[0x80] &= ~0x10
            return self.high[0x80]
        if register == 0xA3:
            status = 0x10 if self.status_saturated else 0
            if self.high[0x80] & 0x02 and not self.never_valid:
                self._valid_left -= 1
                if self._valid_left <= 0:
                    return status | 0x40
            return status
        if register == 0x94:
            self._latched = self._adc_values()
            self.measurements += 1
            return 0x80 if self.status_saturated else 0
        if 0x95 <= register <= 0xA0:
            value = self._latched[(register - 0x95) // 2]
            return (value >> 8) if (register - 0x95) % 2 else value & 0xFF
        return self.high.get(register, 0)

    def write(self, register: int, value: int) -> None:
        if register < 0x80:
            if self._bank_low():
                self.low[register] = value
            elif register < 20 and (self.high[0xAF] >> 3) & 3 == 2:
                self.smux_ram[register] = value
            return
        if register == 0x80:
            if value & 0x10 and (self.high[0xAF] >> 3) & 3 == 2:
                self.smux_chain = list(self.smux_ram)
                self._smux_left = self.smux_polls
            if value & 0x02 and not self.high[0x80] & 0x02:
                self._valid_left = self.valid_polls
        self.high[register] = value


class FakeI2C:
    """An I2C bus with the fake chips at their addresses."""

    def __init__(self, pca: bool = True, sensor: bool = True) -> None:
        self.devices: dict[int, object] = {}
        self.pca = FakePca9685()
        self.sensor = FakeAs7341()
        if pca:
            self.devices[PCA_ADDRESS] = self.pca
        if sensor:
            self.devices[AS7341_ADDRESS] = self.sensor
        self.dead = False
        self.fail_writes = False
        self.fail_write_in = -1
        self.closed = False

    def _device(self, address: int, writing: bool = False):
        if self.dead or address not in self.devices:
            raise OSError(121, "Remote I/O error")
        if writing:
            if self.fail_write_in == 0:
                self.fail_writes = True
            self.fail_write_in -= 1
            if self.fail_writes:
                raise OSError(5, "Input/output error")
        return self.devices[address]

    def read_byte_data(self, address, register):
        return self._device(address).read(register)

    def write_byte_data(self, address, register, value):
        self._device(address, True).write(register, value)

    def read_i2c_block_data(self, address, register, length):
        device = self._device(address)
        return [device.read(register + i) for i in range(length)]

    def write_i2c_block_data(self, address, register, data):
        device = self._device(address, True)
        for i, value in enumerate(data):
            device.write(register + i, value)

    def close(self):
        self.closed = True


class FakeOutput:
    def __init__(self, gpio: int, initial_high: bool) -> None:
        self.gpio = gpio
        self.level = initial_high
        self.levels = [initial_high]
        self.fail = False
        self.closed = False

    def set(self, high: bool) -> None:
        if self.fail:
            raise OSError("GPIO write failed")
        self.level = high
        self.levels.append(high)

    def close(self) -> None:
        self.closed = True


class FakeInput:
    def __init__(self, gpio: int = 0, pull_up: bool = True) -> None:
        self.gpio = gpio
        self.pull_up = pull_up
        self.level = False
        self.fail = False
        self.closed = False

    def is_high(self) -> bool:
        if self.fail:
            raise OSError("GPIO read failed")
        return self.level

    def close(self) -> None:
        self.closed = True


class FakeGpio:
    """Hands out pins and remembers them by GPIO number."""

    def __init__(self) -> None:
        self.outputs: dict[int, FakeOutput] = {}
        self.inputs: dict[int, FakeInput] = {}
        self.missing = False

    def open_output(self, gpio: int, initial_high: bool) -> FakeOutput:
        if self.missing:
            raise ImportError("No module named 'gpiozero'")
        self.outputs[gpio] = FakeOutput(gpio, initial_high)
        return self.outputs[gpio]

    def open_input(self, gpio: int, pull_up: bool) -> FakeInput:
        if self.missing:
            raise ImportError("No module named 'gpiozero'")
        pin = self.inputs.get(gpio) or FakeInput(gpio, pull_up)
        pin.pull_up = pull_up
        self.inputs[gpio] = pin
        return pin


class FakePanel:
    """SPI display: sorts the bytes into commands and data by the DC pin."""

    def __init__(self, gpio: FakeGpio, dc_gpio: int) -> None:
        self.gpio = gpio
        self.dc_gpio = dc_gpio
        self.commands: list[tuple[int, bytearray]] = []
        self.opened: tuple[int, int, int, int] | None = None
        self.fail = False
        self.missing = False
        self.closed = False

    def open_spi(self, bus: int, device: int, mode: int, hz: int) -> FakePanel:
        if self.missing:
            raise FileNotFoundError("/dev/spidev0.0")
        self.opened = (bus, device, mode, hz)
        return self

    def write(self, data: bytes) -> None:
        if self.fail:
            raise OSError("SPI write failed")
        assert len(data) <= 4096
        if self.gpio.outputs[self.dc_gpio].level:
            self.commands[-1][1].extend(data)
        else:
            for byte in data:
                self.commands.append((byte, bytearray()))

    def close(self) -> None:
        self.closed = True

    def names(self) -> list[int]:
        return [command for command, _ in self.commands]

    def last(self, command: int) -> bytes:
        return bytes(next(data for c, data in reversed(self.commands) if c == command))


class _Job:
    def __init__(self, result, hang: bool) -> None:
        self._result = result
        self._hang = hang
        self.timeout = None

    def get_result(self, timeout=None):
        self.timeout = timeout
        if self._hang:
            raise TimeoutError("job did not complete")
        return self._result


def make_fake_picamera2(settings, cameras: int = 1):
    """A fresh class that behaves like ``picamera2.Picamera2`` for the driver."""

    class FakePicamera2:
        info = [{"Model": "imx708", "Id": "/base/axi/pcie/rp1/i2c@88000/imx708@1a"}] * cameras
        tuning: ClassVar[dict] = {
            "version": 2.0,
            "algorithms": [
                {"rpi.alsc": {"n_iter": 100, "omega": 1.3}},
                {"rpi.contrast": {"ce_enable": 1, "gamma_curve": [0, 0]}},
            ],
        }
        instances: ClassVar[list] = []
        hang = False
        metadata_override: ClassVar[dict] = {}

        @staticmethod
        def global_camera_info():
            return list(FakePicamera2.info)

        @staticmethod
        def load_tuning_file(name, dir=None):
            FakePicamera2.tuning_name = name
            return copy.deepcopy(FakePicamera2.tuning)

        @staticmethod
        def find_tuning_algo(tuning, name):
            return next(algo for algo in tuning["algorithms"] if name in algo)[name]

        def __init__(self, camera_num=0, tuning=None):
            self.camera_num = camera_num
            self.tuning = tuning
            self.calls: list[str] = []
            self.controls: dict = {}
            self.config = None
            self.frames = 0
            FakePicamera2.instances.append(self)

        def create_still_configuration(self, main=None):
            self.calls.append("create_still_configuration")
            return {"main": dict(main)}

        def configure(self, config):
            self.calls.append("configure")
            self.config = config

        def set_controls(self, controls):
            self.calls.append("set_controls")
            self.controls.update(controls)

        def start(self):
            self.calls.append("start")

        def capture_array(self, name="main", wait=None):
            assert wait is False and name == "main"
            width, height = self.config["main"]["size"]
            self.frames += 1
            frame = np.zeros((height, width, 3), dtype=np.uint8)
            frame[..., 0] = 200  # red first: the array is in R, G, B order
            frame[..., 2] = self.frames
            return _Job(frame, FakePicamera2.hang)

        def capture_metadata(self, wait=None):
            assert wait is False
            metadata = {
                "ExposureTime": settings.camera.exposure_us - 13,
                "AnalogueGain": settings.camera.analogue_gain,
                "ColourGains": settings.camera.colour_gains,
                "LensPosition": settings.camera.lens_position,
            }
            metadata.update(FakePicamera2.metadata_override)
            return _Job(metadata, FakePicamera2.hang)

        def stop(self):
            self.calls.append("stop")

        def close(self):
            self.calls.append("close")

    return FakePicamera2
