#!/usr/bin/env python3
"""Bring-up test of the emergency stop signal contact (F60).

    .venv/bin/python tools/notaustest.py            watch for 30 seconds
    .venv/bin/python tools/notaustest.py --seconds 120

Shows the state live. Press and release the button a few times; then pull
the signal wire off once: that must read as "gedrückt" too.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime

from _common import build, start

from klex.hal import HardwareFault


def main(argv: list[str] | None = None, hardware=None) -> int:
    parser = argparse.ArgumentParser(description="Not-Aus-Meldekontakt beobachten.")
    parser.add_argument("--seconds", type=float, default=30.0, help="Beobachtungsdauer")
    args = parser.parse_args(argv)
    settings, hw = build(hardware)
    estop = hw.estop
    changes: list[bool] = []

    def report(pressed: bool) -> None:
        if not started:  # the state at start is printed below, it is no change
            return
        changes.append(pressed)
        print(f"  {datetime.now():%H:%M:%S}  {'GEDRÜCKT' if pressed else 'entriegelt'}", flush=True)

    started = False
    estop.subscribe(report)
    if not start(estop, "Not-Aus-Eingang"):
        return 1
    started = True
    try:
        pressed = estop.is_pressed()
        print(
            f"GPIO {settings.wiring.estop_gpio}, jetzt: {'GEDRÜCKT' if pressed else 'entriegelt'}."
        )
        print(f"Beobachte {args.seconds:.0f} s. Taster drücken und entriegeln, Ende mit Ctrl-C.")
        hw.clock.sleep(args.seconds)
    except HardwareFault as exc:
        print(f"FEHLER: {exc.fault}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
    finally:
        estop.close()
    print(f"{len(changes)} Wechsel gesehen.")
    if not changes:
        print("Kein Wechsel: Taster nicht betätigt, oder der Kontakt ist nicht angeschlossen.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
