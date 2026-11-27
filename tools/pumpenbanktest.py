#!/usr/bin/env python3
"""Bring-up test of the pump bank through the real driver (F30, F31, T02).

    .venv/bin/python tools/pumpenbanktest.py                 every pump 2 s, one after the other
    .venv/bin/python tools/pumpenbanktest.py --channel 2 --seconds 20

Unlike ``pumpentest.py`` this uses the driver of the device software with
the settings from ``klex.toml`` (channels, run pulse, stop trim). The pumps
are always off at the end, also after Ctrl-C.
"""

from __future__ import annotations

import argparse
import sys

from _common import build, start

from klex.hal import HardwareFault


def main(argv: list[str] | None = None, hardware=None) -> int:
    parser = argparse.ArgumentParser(description="Pumpen über den Treiber einzeln laufen lassen.")
    parser.add_argument("--channel", type=int, help="nur diese Pumpe, 0 bis 4 (Standard: alle)")
    parser.add_argument("--seconds", type=float, default=2.0, help="Laufzeit pro Pumpe")
    args = parser.parse_args(argv)
    settings, hw = build(hardware)
    pumps = hw.pumps
    channels = range(5) if args.channel is None else [args.channel]
    if not start(pumps, "Pumpen (PCA9685)"):
        return 1
    try:
        for channel in channels:
            label = settings.channels.labels[channel] if 0 <= channel < 5 else "?"
            print(f"Pumpe {channel} ({label}): läuft {args.seconds:.1f} s ...", flush=True)
            run = pumps.run(channel, args.seconds)
            print(f"  gelaufen {run.actual_s:.2f} s, steht sie jetzt still?")
            hw.clock.sleep(settings.dosing.pause_between_pumps_s)
    except ValueError as exc:
        print(f"FEHLER: {exc}", file=sys.stderr)
        return 2
    except HardwareFault as exc:
        print(f"FEHLER: {exc.fault}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nAbgebrochen.")
    finally:
        pumps.safe_stop()
        pumps.close()
        print("Alle Pumpenausgänge sind aus.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
