"""F14, T04: repeated capture of the same reference patches."""

from __future__ import annotations

import csv
import json

import pytest

from klex.color import default_card
from klex.hal.sim import CardScene, SimConfig, create_sim_hardware
from klex.vision import create_vision
from klex.vision.repeatability import default_patches, main, measure_repeatability


@pytest.fixture
def setup(hw, settings):
    card = default_card()
    vision = create_vision(settings)
    hw.world.scene = CardScene(card)
    return vision, vision.calibrate(hw.camera.capture(), card), card


def test_t04_six_patches_five_captures_under_the_limit(hw, settings, setup):
    vision, calibration, card = setup
    report = measure_repeatability(hw.camera.capture, vision, calibration, card, settings)

    assert len(report.patches) == 6 and report.captures == 5
    assert all(len(p.captures) == 5 for p in report.patches)
    assert report.limit_delta_e == settings.camera.repeat_delta_e == 3.0
    assert 0 < report.max_spread_delta_e < 1.5
    assert report.passed
    assert all(p.deviation_delta_e < 2.0 for p in report.patches)

    rows = report.rows()
    assert rows[0]["Feld"] == 1 and rows[0]["Name"] == card.patches[0].name
    text = report.to_markdown()
    assert "Streuung Delta E" in text and "Ergebnis T04: erfüllt" in text


def test_a_noisy_camera_fails_t04(settings):
    card = default_card()
    noisy = create_sim_hardware(settings, SimConfig(camera_noise=60.0))
    noisy.initialise()
    noisy.world.scene = CardScene(card)
    loose = settings.with_overrides({"vision": {"patch_max_std": 255.0}})
    calibration = create_vision(loose).calibrate(noisy.camera.capture(), card)
    report = measure_repeatability(
        noisy.camera.capture, create_vision(loose), calibration, card, settings
    )
    assert report.max_spread_delta_e > settings.camera.repeat_delta_e
    assert not report.passed
    assert "nicht erfüllt" in report.to_markdown()


def test_patch_choice_and_arguments(hw, settings, setup):
    vision, calibration, card = setup
    assert default_patches(card, 6) == (0, 5, 9, 14, 18, 23)
    assert default_patches(card, 99) == tuple(range(24))
    report = measure_repeatability(
        hw.camera.capture, vision, calibration, card, settings, patches=[12, 13], captures=2
    )
    assert [p.index for p in report.patches] == [12, 13] and report.captures == 2
    with pytest.raises(ValueError):
        measure_repeatability(hw.camera.capture, vision, calibration, card, settings, captures=1)
    with pytest.raises(ValueError):
        measure_repeatability(hw.camera.capture, vision, calibration, card, settings, patches=[24])


def test_script_runs_in_the_simulator(tmp_path, monkeypatch, capsys, setup):
    _, calibration, _ = setup
    monkeypatch.setenv("KLEX_HW", "sim")
    monkeypatch.setenv("KLEX_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("KLEX_CONFIG", raising=False)
    table = tmp_path / "out" / "t04.csv"
    assert main(["--csv", str(table)]) == 0
    out = capsys.readouterr().out
    assert "Neu kalibriert" in out and "Ergebnis T04: erfüllt" in out
    with table.open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 6 and float(rows[0]["Streuung Delta E"]) < 3.0

    stored = tmp_path / "kamera.json"
    stored.write_text(json.dumps(calibration.to_dict()), encoding="utf-8")
    assert main(["--kalibrierung", str(stored), "--felder", "1", "24", "--aufnahmen", "3"]) == 0
    out = capsys.readouterr().out
    assert "Neu kalibriert" not in out and "Aufnahmen pro Feld: 3" in out
