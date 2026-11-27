"""Spectral sensor AS7341 over I2C (F40).

Registers and bits are from the ams data sheet "AS7341, 11-Channel
Multi-Spectral Digital Sensor", DS000504 v3-00 (2020-Jun-25):

* ID 0x92, bits 7:2 read 001001.
* ENABLE 0x80: bit 0 PON, bit 1 SP_EN, bit 4 SMUXEN.
* ATIME 0x81, ASTEP 0xCA/0xCB: integration time
  (ATIME + 1) x (ASTEP + 1) x 2.78 us, and the same product is the ADC full
  scale, capped at 65535 (equation 2).
* CFG1 0xAA: gain code 0 to 10 for 0.5x to 512x.
* CFG6 0xAF bits 4:3 SMUX_CMD, 2 writes the configuration from RAM.
* CFG0 0xA9 bit 4 REG_BANK: 1 gives access to registers 0x60 to 0x74.
* CONFIG 0x70 bit 3 LED_SEL, LED 0x74 bit 7 LED_ACT, bits 6:0 LED_DRIVE with
  4 mA + 2 mA per step.
* STATUS2 0xA3: bit 6 AVALID, bit 4 ASAT_DIGITAL, bit 3 ASAT_ANALOG.
* ASTATUS 0x94: bit 7 ASAT_STATUS. "Reading the ASTATUS register latches all
  12 spectral data bytes"; data follow at 0x95 to 0xA0, low byte first.

The sensor has six ADCs for eleven photodiodes, so the eight colour channels
take two measurements with two SMUX settings: F1 to F4 and F5 to F8, each
with clear and NIR. The two 20-byte SMUX tables are the ones of the ams
application note as used in the Adafruit AS7341 driver (MIT licence). Clear
and NIR are measured twice and averaged.
"""

from __future__ import annotations

import threading

from klex.config import Settings
from klex.hal.interfaces import (
    Clock,
    Component,
    Fault,
    HardwareFault,
    SafetyViolation,
    SensorReading,
)
from klex.hal.real.bus import I2CBus, SharedI2C
from klex.hal.real.faults import DeviceError, fault_from

REG_CONFIG = 0x70
REG_LED = 0x74
REG_ENABLE = 0x80
REG_ATIME = 0x81
REG_ID = 0x92
REG_ASTATUS = 0x94
REG_STATUS2 = 0xA3
REG_CFG0 = 0xA9
REG_CFG1 = 0xAA
REG_CFG6 = 0xAF
REG_ASTEP_L = 0xCA

ENABLE_PON = 0x01
ENABLE_SP_EN = 0x02
ENABLE_SMUXEN = 0x10
ID_MASK, ID_VALUE = 0xFC, 0b001001 << 2
CFG0_REG_BANK = 0x10
CFG6_SMUX_WRITE = 2 << 3
CONFIG_LED_SEL = 0x08
LED_ACT = 0x80
STATUS2_AVALID = 0x40
STATUS2_ASAT_DIGITAL = 0x10
STATUS2_ASAT_ANALOG = 0x08
ASTATUS_ASAT = 0x80

STEP_US = 2.78
ADC_MAX = 65535
POLL_S = 0.002

GAIN_CODES = {0.5: 0, 1: 1, 2: 2, 4: 3, 8: 4, 16: 5, 32: 6, 64: 7, 128: 8, 256: 9, 512: 10}

# SMUX RAM, registers 0x00 to 0x13. ADC0 to ADC3 carry the four colour
# channels of the half, ADC4 clear, ADC5 NIR.
SMUX_F1_F4 = (
    0x30, 0x01, 0x00, 0x00, 0x00, 0x42, 0x00, 0x00, 0x50, 0x00,
    0x00, 0x00, 0x20, 0x04, 0x00, 0x30, 0x01, 0x50, 0x00, 0x06,
)  # fmt: skip
SMUX_F5_F8 = (
    0x00, 0x00, 0x00, 0x40, 0x02, 0x00, 0x10, 0x03, 0x50, 0x10,
    0x03, 0x00, 0x00, 0x00, 0x24, 0x00, 0x00, 0x50, 0x00, 0x06,
)  # fmt: skip


def led_drive_for(current_ma: int) -> int:
    if not 4 <= current_ma <= 258:
        raise ValueError(f"AS7341 LED current must be 4 to 258 mA, not {current_ma}")
    return (current_ma - 4) // 2


class RealColourSensor:
    component = Component.SENSOR

    def __init__(self, settings: Settings, i2c: SharedI2C, clock: Clock) -> None:
        sensor = settings.sensor
        self._i2c = i2c
        self._clock = clock
        self._address = settings.wiring.as7341_address
        self._timeout_s = sensor.timeout_s
        if sensor.gain not in GAIN_CODES:
            raise ValueError(f"sensor.gain must be one of {sorted(GAIN_CODES)}, not {sensor.gain}")
        if not 0 <= sensor.atime <= 255 or not 0 <= sensor.astep <= 65534:
            raise ValueError("sensor.atime must be 0 to 255 and sensor.astep 0 to 65534")
        if sensor.atime == 0 and sensor.astep == 0:
            raise ValueError("sensor.atime and sensor.astep must not both be 0")
        self._gain_code = GAIN_CODES[sensor.gain]
        self._atime = sensor.atime
        self._astep = sensor.astep
        self._led_drive = led_drive_for(sensor.led_current_ma)
        self.full_scale = min((self._atime + 1) * (self._astep + 1), ADC_MAX)
        self.integration_s = (self._atime + 1) * (self._astep + 1) * STEP_US / 1_000_000
        self._lock = threading.RLock()
        self._initialised = False
        self._led_on = False

    def initialise(self) -> None:
        with self._lock:
            self._initialised = False
            try:
                bus = self._i2c.get()
                self._require_chip(bus)
                bus.write_byte_data(self._address, REG_ENABLE, ENABLE_PON)
                bus.write_byte_data(self._address, REG_ATIME, self._atime)
                bus.write_i2c_block_data(
                    self._address, REG_ASTEP_L, [self._astep & 0xFF, self._astep >> 8]
                )
                bus.write_byte_data(self._address, REG_CFG1, self._gain_code)
                self._write_led(bus, False)
            except Exception as exc:
                raise HardwareFault(fault_from(self.component, exc, "initialise")) from exc
            self._initialised = True

    def _require_chip(self, bus: I2CBus) -> None:
        chip = bus.read_byte_data(self._address, REG_ID)
        if chip & ID_MASK != ID_VALUE:
            raise DeviceError(f"device at 0x{self._address:02X} is not an AS7341 (ID 0x{chip:02X})")

    def _write_led(self, bus: I2CBus, on: bool) -> None:
        # The LED registers sit in the lower register bank.
        bus.write_byte_data(self._address, REG_CFG0, CFG0_REG_BANK)
        try:
            bus.write_byte_data(self._address, REG_CONFIG, CONFIG_LED_SEL)
            bus.write_byte_data(self._address, REG_LED, (LED_ACT if on else 0) | self._led_drive)
        finally:
            bus.write_byte_data(self._address, REG_CFG0, 0x00)
        self._led_on = on

    def _require_initialised(self) -> None:
        if not self._initialised:
            raise SafetyViolation("sensor used before initialise()")

    def set_led(self, on: bool) -> None:
        with self._lock:
            self._require_initialised()
            try:
                self._write_led(self._i2c.get(), bool(on))
            except Exception as exc:
                raise HardwareFault(fault_from(self.component, exc, "set LED")) from exc

    def led_is_on(self) -> bool:
        return self._led_on

    def read(self) -> SensorReading:
        with self._lock:
            self._require_initialised()
            try:
                bus = self._i2c.get()
                low = self._measure(bus, SMUX_F1_F4)
                high = self._measure(bus, SMUX_F5_F8)
            except Exception as exc:
                raise HardwareFault(fault_from(self.component, exc, "read")) from exc
            return SensorReading(
                spectral=tuple(float(v) for v in (*low[:4], *high[:4])),
                clear=(low[4] + high[4]) / 2,
                nir=(low[5] + high[5]) / 2,
                led_on=self._led_on,
            )

    def _wait(self, bus: I2CBus, register: int, mask: int, want_set: bool, what: str) -> None:
        deadline = self._clock.now() + self._timeout_s
        while bool(bus.read_byte_data(self._address, register) & mask) != want_set:
            if self._clock.now() >= deadline:
                raise TimeoutError(f"AS7341: {what} not finished after {self._timeout_s} s")
            self._clock.sleep(POLL_S)

    def _measure(self, bus: I2CBus, smux: tuple[int, ...]) -> list[int]:
        """One integration with one SMUX setting: six ADC values."""
        address = self._address
        bus.write_byte_data(address, REG_ENABLE, ENABLE_PON)
        bus.write_byte_data(address, REG_CFG6, CFG6_SMUX_WRITE)
        bus.write_i2c_block_data(address, 0x00, list(smux))
        bus.write_byte_data(address, REG_ENABLE, ENABLE_PON | ENABLE_SMUXEN)
        self._wait(bus, REG_ENABLE, ENABLE_SMUXEN, False, "SMUX command")
        bus.write_byte_data(address, REG_ENABLE, ENABLE_PON | ENABLE_SP_EN)
        try:
            self._clock.sleep(self.integration_s)
            self._wait(bus, REG_STATUS2, STATUS2_AVALID, True, "measurement")
            status2 = bus.read_byte_data(address, REG_STATUS2)
            # ASTATUS first: reading it latches the twelve data bytes.
            raw = bus.read_i2c_block_data(address, REG_ASTATUS, 13)
        finally:
            bus.write_byte_data(address, REG_ENABLE, ENABLE_PON)
        values = [raw[1 + 2 * i] | (raw[2 + 2 * i] << 8) for i in range(6)]
        saturated = (
            status2 & (STATUS2_ASAT_DIGITAL | STATUS2_ASAT_ANALOG)
            or raw[0] & ASTATUS_ASAT
            or max(values) >= self.full_scale
        )
        if saturated:
            raise DeviceError(
                f"AS7341 saturated (highest count {max(values)} of {self.full_scale}): "
                "lower sensor.gain, the integration time or the LED current"
            )
        return values

    def check(self) -> Fault | None:
        with self._lock:
            try:
                self._require_chip(self._i2c.get())
            except Exception as exc:
                return fault_from(self.component, exc, "check")
            return None

    def close(self) -> None:
        with self._lock:
            bus = self._i2c.opened()
            if bus is not None and self._initialised:
                try:
                    self._write_led(bus, False)
                    bus.write_byte_data(self._address, REG_ENABLE, 0x00)
                except Exception:
                    pass
            self._led_on = False
            self._initialised = False
