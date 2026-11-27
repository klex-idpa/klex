#!/usr/bin/env python3
"""Bring-up test of the status display (F04).

    .venv/bin/python tools/displaytest.py
    .venv/bin/python tools/displaytest.py --seconds 1

First a test pattern: four bars red, green, blue, white from left to right
and a white frame around the whole picture. Then every state of the device
as the display will show it, and an abort with a reason.
"""

from __future__ import annotations

import argparse
import sys

import numpy as np
from _common import build, start

from klex.control import State
from klex.hal import DisplayStatus, HardwareFault


def test_pattern(width: int, height: int) -> np.ndarray:
    image = np.zeros((height, width, 3), dtype=np.uint8)
    for index, colour in enumerate(((255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255))):
        image[:, index * width // 4 : (index + 1) * width // 4] = colour
    # Top half full brightness, bottom half darker: shows a wrong byte order.
    image[height // 2 :] //= 3
    image[:2] = image[-2:] = 255
    image[:, :2] = image[:, -2:] = 255
    return image


def main(argv: list[str] | None = None, hardware=None) -> int:
    parser = argparse.ArgumentParser(description="Statusdisplay prüfen.")
    parser.add_argument("--seconds", type=float, default=2.0, help="Dauer pro Bild")
    args = parser.parse_args(argv)
    settings, hw = build(hardware)
    display = hw.display
    wiring = settings.wiring
    if not start(display, "Display"):
        print("  Prüfen: SPI eingeschaltet? Pins DC, RST, BL in klex.toml?", file=sys.stderr)
        return 1
    try:
        print("Testbild: Balken Rot, Grün, Blau, Weiss von links, weisser Rahmen ringsum.")
        display.show_image(test_pattern(wiring.display_width, wiring.display_height))
        hw.clock.sleep(2 * args.seconds)
        for number, state in enumerate(State, start=1):
            print(f"Zustand {state.value}")
            display.show(
                DisplayStatus(state.value, round=min(number, 6), max_rounds=6, delta_e=4.2)
            )
            hw.clock.sleep(args.seconds)
        print("Abbruch mit Grund")
        display.show(
            DisplayStatus(State.ABORT.value, round=2, max_rounds=6, reason="Not-Aus betätigt")
        )
        hw.clock.sleep(2 * args.seconds)
        display.show(DisplayStatus(State.IDLE.value))
    except HardwareFault as exc:
        print(f"FEHLER: {exc.fault}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nAbgebrochen.")
    finally:
        display.close()
    print("Display angesteuert. Das Skript kann nicht sehen, ob etwas erschien:")
    print("  Farben vertauscht oder negativ  -> wiring.display_invert umstellen")
    print("  Bild verschoben oder Rand fehlt -> wiring.display_x_offset / display_y_offset")
    print("  Bild gedreht                    -> wiring.display_rotation")
    print("  Bild bleibt dunkel              -> wiring.display_spi_mode = 3, Pins prüfen")
    return 0


if __name__ == "__main__":
    sys.exit(main())
