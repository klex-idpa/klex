"""Status display: 1.54 inch SPI LCD, assumed ST7789 with 240 x 240 (F04).

The exact part is not known yet. Controller, size, rotation, offsets, SPI
mode and pins are in ``Settings.wiring``.

Commands are the standard MIPI DCS ones the ST7789 uses (Sitronix ST7789V
data sheet, section 9.1): SWRESET 01h, SLPOUT 11h, NORON 13h, INVON 21h,
INVOFF 20h, DISPOFF 28h, DISPON 29h, CASET 2Ah, RASET 2Bh, RAMWR 2Ch,
MADCTL 36h, COLMOD 3Ah with 55h for 16 bits per pixel. Waiting times after
reset and sleep-out follow the data sheet (120 ms) and the Pimoroni and
Adafruit ST7789 drivers (both MIT), which also send the inversion command
for these IPS panels and pixel data as RGB565 with the high byte first.

The display is write-only: MISO is not connected on these boards, so a
display that is unplugged cannot be told from one that works. ``check()``
can only report a failed SPI or GPIO access.
"""

from __future__ import annotations

import threading

import numpy as np

from klex.config import Settings
from klex.hal.interfaces import (
    Clock,
    Component,
    DisplayStatus,
    Fault,
    HardwareFault,
    SafetyViolation,
)
from klex.hal.real.bus import (
    OutputOpener,
    OutputPin,
    SpiOpener,
    SpiPort,
    open_output,
    open_spi,
)
from klex.hal.real.faults import fault_from
from klex.hal.real.render import render_status, to_rgb565

SWRESET = 0x01
SLPOUT = 0x11
NORON = 0x13
INVOFF = 0x20
INVON = 0x21
DISPOFF = 0x28
DISPON = 0x29
CASET = 0x2A
RASET = 0x2B
RAMWR = 0x2C
MADCTL = 0x36
COLMOD = 0x3A

COLMOD_16BIT = 0x55
RESET_PULSE_S = 0.02
AFTER_RESET_S = 0.15
AFTER_SLEEP_OUT_S = 0.12
CHUNK = 4096


class RealStatusDisplay:
    component = Component.DISPLAY

    def __init__(
        self,
        settings: Settings,
        clock: Clock,
        spi_opener: SpiOpener | None = None,
        output_opener: OutputOpener | None = None,
    ) -> None:
        self._wiring = settings.wiring
        self._clock = clock
        self._spi_opener = spi_opener or open_spi
        self._output_opener = output_opener or open_output
        self._lock = threading.RLock()
        self._spi: SpiPort | None = None
        self._dc: OutputPin | None = None
        self._reset: OutputPin | None = None
        self._backlight: OutputPin | None = None
        self._initialised = False
        self._fault: Fault | None = None
        self.current: DisplayStatus | None = None

    def initialise(self) -> None:
        wiring = self._wiring
        with self._lock:
            self._initialised = False
            try:
                if self._spi is None:
                    self._spi = self._spi_opener(
                        wiring.display_spi_bus,
                        wiring.display_spi_device,
                        wiring.display_spi_mode,
                        wiring.display_spi_hz,
                    )
                if self._dc is None:
                    self._dc = self._output_opener(wiring.display_dc_gpio, False)
                if self._reset is None:
                    self._reset = self._output_opener(wiring.display_reset_gpio, True)
                if self._backlight is None:
                    self._backlight = self._output_opener(
                        wiring.display_backlight_gpio, not wiring.display_backlight_active_high
                    )
                self._start_panel()
            except Exception as exc:
                self._fault = fault_from(self.component, exc, "initialise")
                raise HardwareFault(self._fault) from exc
            self._fault = None
            self._initialised = True

    def _start_panel(self) -> None:
        wiring = self._wiring
        self._reset.set(True)
        self._clock.sleep(RESET_PULSE_S)
        self._reset.set(False)
        self._clock.sleep(RESET_PULSE_S)
        self._reset.set(True)
        self._clock.sleep(AFTER_RESET_S)
        self._command(SWRESET)
        self._clock.sleep(AFTER_RESET_S)
        self._command(SLPOUT)
        self._clock.sleep(AFTER_SLEEP_OUT_S)
        self._command(COLMOD, COLMOD_16BIT)
        # Rotation is done on the picture, so the panel always scans the same way.
        self._command(MADCTL, 0x00)
        self._command(INVON if wiring.display_invert else INVOFF)
        self._command(NORON)
        self._send_picture(np.zeros((wiring.display_height, wiring.display_width, 3), np.uint8))
        self._command(DISPON)
        self._backlight.set(wiring.display_backlight_active_high)

    def _command(self, command: int, *data: int) -> None:
        self._dc.set(False)
        self._spi.write(bytes([command]))
        if data:
            self._dc.set(True)
            self._spi.write(bytes(data))

    def _send_picture(self, image: np.ndarray) -> None:
        wiring = self._wiring
        height, width = image.shape[:2]
        x0, y0 = wiring.display_x_offset, wiring.display_y_offset
        x1, y1 = x0 + width - 1, y0 + height - 1
        self._command(CASET, x0 >> 8, x0 & 0xFF, x1 >> 8, x1 & 0xFF)
        self._command(RASET, y0 >> 8, y0 & 0xFF, y1 >> 8, y1 & 0xFF)
        self._command(RAMWR)
        self._dc.set(True)
        payload = to_rgb565(image)
        for start in range(0, len(payload), CHUNK):
            self._spi.write(payload[start : start + CHUNK])

    def show(self, status: DisplayStatus) -> None:
        wiring = self._wiring
        with self._lock:
            if not self._initialised:
                raise SafetyViolation("display used before initialise()")
            turned = wiring.display_rotation in (90, 270)
            width = wiring.display_height if turned else wiring.display_width
            height = wiring.display_width if turned else wiring.display_height
            image = render_status(status, width, height)
            image = np.rot90(image, k=wiring.display_rotation // 90)
            try:
                self._send_picture(image)
            except Exception as exc:
                self._fault = fault_from(self.component, exc, "show")
                raise HardwareFault(self._fault) from exc
            self._fault = None
            self.current = status

    def show_image(self, image: np.ndarray) -> None:
        """Send an RGB picture of the panel size as it is. For the bring-up
        test pattern (``tools/displaytest.py``), not part of the HAL."""
        wiring = self._wiring
        with self._lock:
            if not self._initialised:
                raise SafetyViolation("display used before initialise()")
            if image.shape != (wiring.display_height, wiring.display_width, 3):
                raise ValueError(
                    f"picture must be {wiring.display_width} x {wiring.display_height}"
                )
            try:
                self._send_picture(image.astype(np.uint8))
            except Exception as exc:
                self._fault = fault_from(self.component, exc, "show")
                raise HardwareFault(self._fault) from exc

    def check(self) -> Fault | None:
        return self._fault

    def close(self) -> None:
        with self._lock:
            if self._initialised:
                try:
                    self._backlight.set(not self._wiring.display_backlight_active_high)
                    self._command(DISPOFF)
                except Exception:
                    self._fault = None
            self._initialised = False
            for name in ("_spi", "_dc", "_reset", "_backlight"):
                part = getattr(self, name)
                setattr(self, name, None)
                if part is not None:
                    try:
                        part.close()
                    except Exception:
                        continue
