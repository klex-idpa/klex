"""Fixed capture settings of the camera (F10).

The values are data in ``Settings.camera``. This module turns them into the
exact controls the real driver (session S6) has to apply, and checks what the
camera reports back. It imports no camera library: the control names are the
ones picamera2 and libcamera use, written as plain strings.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from klex.config import CameraSettings

# picamera2 names its formats after the byte order in memory, read backwards:
# "BGR888" arrives as an array in R, G, B order, which is what ``Camera.capture``
# promises. "RGB888" would swap red and blue.
PIXEL_FORMAT = "BGR888"

# libcamera AfModeEnum.Manual: the lens stays where ``LensPosition`` puts it.
_AF_MODE_MANUAL = 0


def capture_controls(camera: CameraSettings) -> dict[str, Any]:
    """The controls to set before the first frame. Nothing is left automatic."""
    return {
        "AeEnable": False,
        "ExposureTime": camera.exposure_us,
        "AnalogueGain": camera.analogue_gain,
        "FrameDurationLimits": (camera.frame_duration_us, camera.frame_duration_us),
        "AwbEnable": False,
        "ColourGains": camera.colour_gains,
        "AfMode": _AF_MODE_MANUAL,
        "LensPosition": camera.lens_position,
        "Brightness": camera.brightness,
        "Contrast": camera.contrast,
        "Saturation": camera.saturation,
        "Sharpness": camera.sharpness,
        "NoiseReductionMode": camera.noise_reduction,
    }


def stream_configuration(camera: CameraSettings) -> dict[str, Any]:
    """Size and pixel format of the stream ``Camera.capture`` reads from."""
    return {"size": camera.resolution, "format": PIXEL_FORMAT}


# Values the camera reports with every frame. If one of them moves away from
# the configured value, something automatic is still running.
_REPORTED = ("ExposureTime", "AnalogueGain", "ColourGains", "LensPosition")


def check_metadata(metadata: Mapping[str, Any], camera: CameraSettings) -> list[str]:
    """Compare the metadata of a captured frame with the fixed settings.

    Returns one line per deviation, an empty list if the capture was taken
    with the configured values. A value the camera does not report is a
    deviation too: an unverified setting is not a fixed one.
    """
    expected = capture_controls(camera)
    problems = []
    for name in _REPORTED:
        if name not in metadata:
            problems.append(f"{name}: not reported by the camera")
            continue
        wanted = _as_floats(expected[name])
        got = _as_floats(metadata[name])
        if len(wanted) != len(got) or any(
            abs(g - w) > camera.control_tolerance * max(abs(w), 1e-9)
            for g, w in zip(got, wanted, strict=False)
        ):
            problems.append(f"{name}: configured {expected[name]}, camera reports {metadata[name]}")
    return problems


def _as_floats(value: Any) -> tuple[float, ...]:
    if isinstance(value, Sequence):
        return tuple(float(v) for v in value)
    return (float(value),)
