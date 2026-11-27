#!/usr/bin/env python3
"""Bring-up test of the colour sensor AS7341 (F40, T05).

    .venv/bin/python tools/sensortest.py            ten readings with the LED on
    .venv/bin/python tools/sensortest.py --count 20

Shows ten single readings, their mean and spread, how far the brightest
channel is from saturation, and one dark reading with the LED off.
"""

from __future__ import annotations

import argparse
import sys

import numpy as np
from _common import build, start

from klex.hal import HardwareFault, average_readings

NAMES = ("F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "Clear", "NIR")


def _row(label: str, values) -> str:
    return f"{label:>8} " + " ".join(f"{v:7.0f}" for v in values)


def main(argv: list[str] | None = None, hardware=None) -> int:
    parser = argparse.ArgumentParser(description="Farbsensor AS7341 prüfen.")
    parser.add_argument("--count", type=int, default=10, help="Anzahl Messungen (Standard 10)")
    args = parser.parse_args(argv)
    settings, hw = build(hardware)
    sensor = hw.sensor
    if not start(sensor, "Farbsensor"):
        return 1
    try:
        print(
            f"Verstärkung {settings.sensor.gain}x, Integrationszeit "
            f"{sensor.integration_s * 1000:.0f} ms, Vollausschlag {sensor.full_scale}."
        )
        sensor.set_led(True)
        print(f"LED ein ({settings.sensor.led_current_ma} mA). Leuchtet sie?")
        print(_row("", range(0)) + " ".join(f"{n:>7}" for n in NAMES))
        readings = []
        for index in range(args.count):
            readings.append(sensor.read())
            print(_row(f"{index + 1}", readings[-1].as_array()))
        values = np.array([r.as_array() for r in readings])
        mean = average_readings(readings).as_array()
        print(_row("Mittel", mean))
        spread = 100 * values.std(axis=0) / np.maximum(mean, 1)
        print(f"{'Streuung':>8} " + " ".join(f"{v:6.1f}%" for v in spread))
        peak = values[:, :9].max() / sensor.full_scale
        print(f"Hellster Kanal bei {100 * peak:.0f} % des Vollausschlags.")
        if peak > 0.9:
            print("  Zu nah an der Sättigung: sensor.gain oder LED-Strom senken.")
        elif peak < 0.1:
            print("  Sehr dunkel: sensor.gain erhöhen, damit die Auflösung reicht.")
        elif peak < 0.5:
            # White is the brightest thing the sensor ever sees, every mix is
            # darker. So white should use the upper half of the range.
            print("  Hinweis: Über dem weissen Untergrund sind 50 bis 90 % das Ziel.")
            print("  Liegt jetzt Weiss unter dem Sensor, sensor.gain oder LED-Strom erhöhen.")
        sensor.set_led(False)
        dark = sensor.read()
        print(_row("Dunkel", dark.as_array()))
        if dark.clear > 0.2 * mean[8]:
            print("  Dunkelwert hoch: Fremdlicht, die Abschirmung prüfen.")
    except HardwareFault as exc:
        print(f"FEHLER: {exc.fault}", file=sys.stderr)
        return 1
    finally:
        sensor.close()
    print("Farbsensor in Ordnung.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
