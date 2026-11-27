"""F10: fixed capture settings as data."""

from __future__ import annotations

import pytest

from klex.config import ConfigError, Settings
from klex.vision.capture import (
    PIXEL_FORMAT,
    capture_controls,
    check_metadata,
    stream_configuration,
)


def test_controls_come_from_config_and_leave_nothing_automatic(settings):
    camera = settings.camera
    controls = capture_controls(camera)
    assert controls["AeEnable"] is False and controls["AwbEnable"] is False
    assert controls["AfMode"] == 0  # manual focus
    assert controls["ExposureTime"] == camera.exposure_us
    assert controls["AnalogueGain"] == camera.analogue_gain
    assert controls["ColourGains"] == camera.colour_gains
    assert controls["LensPosition"] == camera.lens_position
    assert controls["FrameDurationLimits"] == (camera.frame_duration_us,) * 2

    changed = settings.with_overrides({"camera": {"exposure_us": 12000, "lens_position": 6.5}})
    controls = capture_controls(changed.camera)
    assert controls["ExposureTime"] == 12000 and controls["LensPosition"] == 6.5

    assert stream_configuration(camera) == {"size": camera.resolution, "format": PIXEL_FORMAT}


def test_exposure_must_fit_into_the_frame_time():
    with pytest.raises(ConfigError):
        Settings().with_overrides({"camera": {"exposure_us": 50000}})


def test_metadata_check_finds_automatic_changes(settings):
    camera = settings.camera
    good = {
        "ExposureTime": camera.exposure_us - 30,  # sensors round to whole lines
        "AnalogueGain": camera.analogue_gain,
        "ColourGains": camera.colour_gains,
        "LensPosition": camera.lens_position,
        "Lux": 400.0,
    }
    assert check_metadata(good, camera) == []

    drifted = dict(good, ExposureTime=camera.exposure_us // 2, ColourGains=(2.4, 1.1))
    problems = check_metadata(drifted, camera)
    assert len(problems) == 2
    assert problems[0].startswith("ExposureTime") and problems[1].startswith("ColourGains")

    del good["LensPosition"]
    assert check_metadata(good, camera) == ["LensPosition: not reported by the camera"]
