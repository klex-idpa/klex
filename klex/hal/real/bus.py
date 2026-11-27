"""The only place that imports the hardware libraries for I2C, SPI and GPIO.

The drivers talk to the small Protocols below, so every one of them runs in
tests against fake buses and pins. The libraries (smbus2, spidev, gpiozero
with lgpio) are imported inside the functions, never at module load.

Raspberry Pi 5: the GPIO header sits behind the RP1 chip, RPi.GPIO does not
work there. gpiozero is told to use its lgpio pin factory.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from typing import Any, Protocol


class I2CBus(Protocol):
    """The part of ``smbus2.SMBus`` the drivers use."""

    def read_byte_data(self, address: int, register: int) -> int: ...

    def write_byte_data(self, address: int, register: int, value: int) -> None: ...

    def read_i2c_block_data(self, address: int, register: int, length: int) -> list[int]: ...

    def write_i2c_block_data(self, address: int, register: int, data: Sequence[int]) -> None: ...

    def close(self) -> None: ...


class SpiPort(Protocol):
    """Write-only SPI, as the display needs it."""

    def write(self, data: bytes) -> None: ...

    def close(self) -> None: ...


class OutputPin(Protocol):
    def set(self, high: bool) -> None: ...

    def close(self) -> None: ...


class InputPin(Protocol):
    def is_high(self) -> bool: ...

    def close(self) -> None: ...


I2COpener = Callable[[int], I2CBus]
SpiOpener = Callable[[int, int, int, int], SpiPort]
OutputOpener = Callable[[int, bool], OutputPin]
InputOpener = Callable[[int, bool], InputPin]


class SharedI2C:
    """One I2C bus shared by several drivers, opened on first use.

    Opening is delayed until a driver initialises, so building the device
    object touches no hardware (F06) and a missing bus becomes a fault of the
    component that needs it instead of a crash at start.
    """

    def __init__(self, bus_number: int, opener: I2COpener | None = None) -> None:
        self.bus_number = bus_number
        self._opener = opener or open_i2c
        self._bus: I2CBus | None = None
        self._lock = threading.Lock()

    def get(self) -> I2CBus:
        """Raises ``OSError`` or ``ImportError`` if the bus cannot be opened."""
        with self._lock:
            if self._bus is None:
                self._bus = self._opener(self.bus_number)
            return self._bus

    def opened(self) -> I2CBus | None:
        """The bus if it is open already. Never opens it."""
        return self._bus

    def close(self) -> None:
        with self._lock:
            bus, self._bus = self._bus, None
        if bus is not None:
            try:
                bus.close()
            except Exception:
                return


def open_i2c(bus_number: int) -> I2CBus:
    from smbus2 import SMBus

    return SMBus(bus_number)


class _SpidevPort:
    def __init__(self, device: Any) -> None:
        self._device = device

    def write(self, data: bytes) -> None:
        # writebytes2 splits a long buffer into transfers the kernel accepts.
        self._device.writebytes2(data)

    def close(self) -> None:
        self._device.close()


def open_spi(bus: int, device: int, mode: int, max_speed_hz: int) -> SpiPort:
    import spidev

    spi = spidev.SpiDev()
    spi.open(bus, device)
    spi.mode = mode
    spi.max_speed_hz = max_speed_hz
    return _SpidevPort(spi)


def _pin_factory() -> Any:
    from gpiozero.pins.lgpio import LGPIOFactory

    global _FACTORY
    if _FACTORY is None:
        _FACTORY = LGPIOFactory()
    return _FACTORY


_FACTORY: Any = None


class _GpiozeroOutput:
    def __init__(self, device: Any) -> None:
        self._device = device

    def set(self, high: bool) -> None:
        self._device.value = 1 if high else 0

    def close(self) -> None:
        self._device.close()


class _GpiozeroInput:
    def __init__(self, device: Any) -> None:
        self._device = device

    def is_high(self) -> bool:
        return bool(self._device.pin.state)

    def close(self) -> None:
        self._device.close()


def open_output(gpio: int, initial_high: bool) -> OutputPin:
    """Claim a GPIO as output. It is driven to ``initial_high`` at once."""
    from gpiozero import DigitalOutputDevice

    device = DigitalOutputDevice(
        gpio, active_high=True, initial_value=initial_high, pin_factory=_pin_factory()
    )
    return _GpiozeroOutput(device)


def open_input(gpio: int, pull_up: bool) -> InputPin:
    """Claim a GPIO as input, with the internal pull-up or pull-down."""
    from gpiozero import DigitalInputDevice

    device = DigitalInputDevice(gpio, pull_up=pull_up, pin_factory=_pin_factory())
    return _GpiozeroInput(device)
