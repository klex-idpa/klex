#!/usr/bin/env python3
"""Bring-up test of the camera (F10).

    .venv/bin/python tools/kameratest.py                 saves kameratest.png
    .venv/bin/python tools/kameratest.py bild.png

Starts the camera with the fixed settings, shows what the camera reports
back, saves one frame and compares three frames in a row. Hold something
plainly red into the picture to check the colour order: R must be largest.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
from _common import build, start

from klex.hal import HardwareFault
from klex.vision.capture import capture_controls, check_metadata

SHOWN = ("ExposureTime", "AnalogueGain", "DigitalGain", "ColourGains", "LensPosition",
         "FrameDuration", "ColourTemperature", "Lux", "AeLocked", "AfState")  # fmt: skip


def main(argv: list[str] | None = None, hardware=None) -> int:
    parser = argparse.ArgumentParser(description="Kamera prüfen und ein Bild speichern.")
    parser.add_argument("file", nargs="?", default="kameratest.png", help="Zieldatei (PNG)")
    args = parser.parse_args(argv)
    settings, hw = build(hardware)
    camera = hw.camera
    print("Gesetzte Controls:")
    for name, value in capture_controls(settings.camera).items():
        print(f"  {name:20} {value}")
    if not start(camera, "Kamera"):
        print("  Prüfen: Flachbandkabel, 'rpicam-hello --list-cameras'.", file=sys.stderr)
        return 1
    try:
        metadata = camera.metadata()
        print("Die Kamera meldet:")
        for name in SHOWN:
            if name in metadata:
                print(f"  {name:20} {metadata[name]}")
        problems = check_metadata(metadata, settings.camera)
        for line in problems:
            print(f"  ABWEICHUNG {line}")
        frames = [camera.capture() for _ in range(3)]
        frame = frames[0]
        print(f"Bild: {frame.shape[1]} x {frame.shape[0]}, {frame.dtype}.")
        means = [f.reshape(-1, 3).mean(axis=0) for f in frames]
        for index, mean in enumerate(means, start=1):
            print(f"  Bild {index}: Mittel R {mean[0]:6.2f}  G {mean[1]:6.2f}  B {mean[2]:6.2f}")
        drift = max(abs(m - means[0]).max() for m in means)
        print(f"  Grösste Änderung zwischen den Bildern: {drift:.2f} (fest heisst nahe 0).")
        peak = frame.reshape(-1, 3).max(axis=0)
        print(
            f"  Hellster Wert R {peak[0]}  G {peak[1]}  B {peak[2]} (Weiss soll unter 240 bleiben)."
        )
        target = Path(args.file)
        if not cv2.imwrite(str(target), cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)):
            print(f"FEHLER: {target} lässt sich nicht schreiben.", file=sys.stderr)
            return 1
        print(f"Gespeichert: {target.resolve()}")
    except HardwareFault as exc:
        print(f"FEHLER: {exc.fault}", file=sys.stderr)
        return 1
    finally:
        camera.close()
    if problems:
        print("Kamera läuft, hält aber die festen Einstellungen nicht.")
        return 1
    print("Kamera in Ordnung. Bild ansehen: scharf, Farben richtig, Rot ist rot?")
    return 0


if __name__ == "__main__":
    sys.exit(main())
