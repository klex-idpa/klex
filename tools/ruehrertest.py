#!/usr/bin/env python3
"""Bring-up test of the stirrer output (F33).

    .venv/bin/python tools/ruehrertest.py            on for 5 seconds, then off
    .venv/bin/python tools/ruehrertest.py --seconds 10 --repeat 3

The stirrer is always switched off at the end, also after Ctrl-C.
"""

from __future__ import annotations

import argparse
import sys

from _common import build, start

from klex.hal import HardwareFault


def main(argv: list[str] | None = None, hardware=None) -> int:
    parser = argparse.ArgumentParser(description="Rührer ein- und ausschalten.")
    parser.add_argument("--seconds", type=float, default=5.0, help="Einschaltdauer")
    parser.add_argument("--repeat", type=int, default=1, help="Anzahl Wiederholungen")
    args = parser.parse_args(argv)
    if not 0 < args.seconds <= 120:
        print("FEHLER: Die Dauer muss über 0 und höchstens 120 s sein.", file=sys.stderr)
        return 2
    settings, hw = build(hardware)
    stirrer = hw.stirrer
    wiring = settings.wiring
    where = (
        f"GPIO {wiring.stirrer_gpio}"
        if wiring.stirrer_output == "gpio"
        else f"PCA9685 Kanal {wiring.stirrer_pca_channel}"
    )
    if not start(stirrer, f"Rührer ({where})"):
        return 1
    try:
        for index in range(args.repeat):
            print(f"Lauf {index + 1}: EIN für {args.seconds:.0f} s. Dreht der Rührfisch?")
            stirrer.on()
            hw.clock.sleep(args.seconds)
            stirrer.off()
            print("AUS. Steht er?")
            hw.clock.sleep(min(2.0, args.seconds))
    except HardwareFault as exc:
        print(f"FEHLER: {exc.fault}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nAbgebrochen.")
    finally:
        stirrer.safe_stop()
        stirrer.close()
        print("Rührer ist aus.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
