"""PCA9685 16-channel PWM controller over I2C.

Register addresses, bit positions and timing are from the NXP data sheet
"PCA9685, 16-channel, 12-bit PWM Fm+ I2C-bus LED controller", rev. 4,
16 April 2015:

* table 4: MODE1 00h, MODE2 01h, LED0_ON_L 06h (four registers per channel),
  ALL_LED_OFF_H FDh, PRE_SCALE FEh.
* table 5: MODE1 bit 5 AI (auto-increment), bit 4 SLEEP (set after power-on).
  "It takes 500 us max. for the oscillator to be up and running once SLEEP bit
  has been set to logic 0."
* table 6: MODE2 bit 2 OUTDRV, totem pole outputs.
* section 7.3.3: bit 4 of LEDn_OFF_H is "full OFF", bit 4 of LEDn_ON_H is
  "full ON"; full OFF wins. Full OFF is the power-on default.
* section 7.3.5, equation 1: prescale = round(osc / (4096 x rate)) - 1, from
  3 to 255, and "can only be set when the SLEEP bit of MODE1 register is set
  to logic 1".
"""

from __future__ import annotations

import threading
import time

from klex.hal.real.bus import SharedI2C
from klex.hal.real.faults import DeviceError

MODE1 = 0x00
MODE2 = 0x01
LED0_ON_L = 0x06
ALL_LED_OFF_H = 0xFD
PRE_SCALE = 0xFE

MODE1_AI = 0x20
MODE1_SLEEP = 0x10
MODE2_OUTDRV = 0x04
FULL = 0x10  # bit 4 of LEDn_ON_H (full on) and of LEDn_OFF_H (full off)

PRESCALE_MIN, PRESCALE_MAX = 3, 255
N_OUTPUTS = 16
STEPS = 4096
OSCILLATOR_START_S = 0.001


class Pca9685Error(DeviceError):
    """The chip answered, but not as a configured PCA9685 would."""


def prescale_for(frame_hz: float, oscillator_hz: int) -> int:
    prescale = round(oscillator_hz / (STEPS * frame_hz)) - 1
    if not PRESCALE_MIN <= prescale <= PRESCALE_MAX:
        raise ValueError(f"PCA9685 cannot produce {frame_hz} Hz")
    return prescale


class Pca9685:
    """One chip, shared by the pump bank and (if so wired) the stirrer.

    Methods raise ``OSError`` when the bus fails and ``Pca9685Error`` when the
    chip answers wrongly. Thread-safe.
    """

    def __init__(
        self, i2c: SharedI2C, address: int, frame_hz: float, oscillator_hz: int = 25_000_000
    ) -> None:
        self._i2c = i2c
        self.address = address
        self.oscillator_hz = oscillator_hz
        self.prescale = prescale_for(frame_hz, oscillator_hz)
        self._lock = threading.RLock()
        self._configured = False

    @property
    def frame_hz(self) -> float:
        return self.oscillator_hz / (STEPS * (self.prescale + 1))

    def ticks_for(self, pulse_us: float) -> int:
        ticks = round(pulse_us * self.frame_hz * STEPS / 1_000_000)
        if not 0 < ticks < STEPS:
            raise ValueError(f"a pulse of {pulse_us} us does not fit the frame")
        return ticks

    def configure(self) -> None:
        """Set the frame rate. Idempotent, and no output changes by it.

        Calling it again after another user of the chip has switched an output
        on must not disturb that output, so the sleep cycle only happens when
        the chip is not set up yet (after power-on or a brown-out).
        """
        with self._lock:
            bus = self._i2c.get()
            mode1 = bus.read_byte_data(self.address, MODE1)
            prescale = bus.read_byte_data(self.address, PRE_SCALE)
            if mode1 & MODE1_SLEEP or prescale != self.prescale or not mode1 & MODE1_AI:
                # Outputs low before the oscillator is touched.
                bus.write_byte_data(self.address, ALL_LED_OFF_H, FULL)
                bus.write_byte_data(self.address, MODE1, MODE1_SLEEP | MODE1_AI)
                bus.write_byte_data(self.address, PRE_SCALE, self.prescale)
                bus.write_byte_data(self.address, MODE2, MODE2_OUTDRV)
                bus.write_byte_data(self.address, MODE1, MODE1_AI)
                time.sleep(OSCILLATOR_START_S)
                if bus.read_byte_data(self.address, PRE_SCALE) != self.prescale:
                    raise Pca9685Error("PCA9685 did not accept the prescaler")
            self._configured = True

    def probe(self) -> None:
        """Raise if the chip is gone or lost its configuration (brown-out)."""
        with self._lock:
            bus = self._i2c.get()
            mode1 = bus.read_byte_data(self.address, MODE1)
            if not self._configured:
                return
            if mode1 & MODE1_SLEEP or bus.read_byte_data(self.address, PRE_SCALE) != self.prescale:
                raise Pca9685Error("PCA9685 lost its configuration (reset or brown-out)")

    def _write_channel(self, channel: int, on: int, off: int) -> None:
        if not 0 <= channel < N_OUTPUTS:
            raise ValueError(f"PCA9685 has no output {channel}")
        with self._lock:
            self._i2c.get().write_i2c_block_data(
                self.address,
                LED0_ON_L + 4 * channel,
                [on & 0xFF, on >> 8, off & 0xFF, off >> 8],
            )

    def set_pulse(self, channel: int, pulse_us: float) -> None:
        """One pulse of ``pulse_us`` per frame, starting at the frame start."""
        self._write_channel(channel, 0, self.ticks_for(pulse_us))

    def set_off(self, channel: int) -> None:
        """No pulses: the output stays low."""
        self._write_channel(channel, 0, FULL << 8)

    def set_on(self, channel: int) -> None:
        """Constant high level, for a MOSFET or relay."""
        self._write_channel(channel, FULL << 8, 0)

    def try_off(self, channels: tuple[int, ...]) -> bool:
        """Switch outputs off without ever raising or opening the bus.

        Used by the safe stop. A bus that was never opened has never sent a
        signal, so there is nothing to switch off then.
        """
        if self._i2c.opened() is None:
            return True
        ok = True
        for channel in channels:
            try:
                self.set_off(channel)
            except Exception:
                ok = False
        return ok
