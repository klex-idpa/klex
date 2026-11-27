"""The test protocol runner itself, on the simulator in both optics modes."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from klex.api.db import CalibrationKind, Database
from klex.color.reference import ReferenceCard
from klex.config import Settings
from klex.control import Mode, State
from klex.hal import Component, PumpCalibration
from klex.hal.sim import CardScene
from klex.protokoll import (
    CHECKS,
    FORMS,
    Bench,
    ConsolePerson,
    ProtocolWriter,
    Result,
    SimPerson,
    open_bench,
    run_check,
)
from klex.protokoll.__main__ import main
from klex.protokoll.forms import all_forms_markdown

OPTICS = ("shares", "path")


@pytest.fixture(scope="module")
def prepared(tmp_path_factory) -> dict[str, Path]:
    """One calibrated and trained simulated device per optics mode.

    Preparing takes a few seconds, so every test works on a copy of it.
    """
    folders = {}
    for optics in OPTICS:
        folder = tmp_path_factory.mktemp(f"geraet-{optics}")
        with open_bench(Settings(), SimPerson(), optics, folder):
            pass
        folders[optics] = folder
    return folders


@pytest.fixture
def device(prepared, tmp_path, request):
    """Opens a bench on a private copy of the prepared device."""
    opened = []

    def open_(optics: str = "shares", person=None) -> Bench:
        folder = tmp_path / f"copy-{len(opened)}"
        shutil.copytree(prepared[optics], folder)
        manager = open_bench(Settings(), person or SimPerson("Prüferin"), optics, folder)
        opened.append(manager)
        return manager.__enter__()

    yield open_
    for manager in reversed(opened):
        manager.__exit__(None, None, None)


def failed(entry) -> list[str]:
    return [c.text for c in entry.criteria if not c.passed]


# Every test, both optics modes ---------------------------------------------------


@pytest.mark.parametrize("optics", OPTICS)
@pytest.mark.parametrize("test_id", list(CHECKS))
def test_every_check_passes_in_simulation(device, tmp_path, optics, test_id):
    bench = device(optics)
    writer = ProtocolWriter(tmp_path / "protokoll")
    entry = run_check(bench, CHECKS[test_id], writer)

    assert entry.result is Result.PASSED, (failed(entry), entry.notes)
    # A complete entry: who, when, what, on which device, values and criteria.
    assert entry.test == test_id and entry.operator == "Prüferin"
    assert entry.device == f"Simulator, Optik «{optics}»"
    assert entry.software and entry.started_at.tzinfo is not None
    assert entry.criteria and (entry.tables or entry.facts)

    # Stored twice: for people and for machines.
    text = writer.markdown.read_text(encoding="utf-8")
    assert f"## {test_id} " in text and "**Ergebnis: bestanden**" in text
    assert "—" not in text
    (line,) = writer.data.read_text(encoding="utf-8").splitlines()
    data = json.loads(line)
    assert data["test"] == test_id and data["result"] == "bestanden"
    assert len(data["criteria"]) == len(entry.criteria)

    # The device is left as it was found: Leerlauf, nothing running.
    status = bench.controller.status()
    assert status.state is State.IDLE and status.mode is Mode.NONE and not status.busy
    assert bench.nothing_runs()
    assert bench.hw.world.pump_flowing() is None and not bench.hw.world.stirrer_turning()


def test_limits_come_from_the_settings(device):
    bench = device()
    entry = run_check(bench, CHECKS["T03"])
    assert {c.setting for c in entry.criteria} == {"dosing.tolerance"}
    assert all(c.limit == "±5 %" for c in entry.criteria)


def test_entries_are_appended(device, tmp_path):
    bench = device()
    writer = ProtocolWriter(tmp_path / "protokoll")
    run_check(bench, CHECKS["T04"], writer)
    run_check(bench, CHECKS["T06"], writer)
    text = writer.markdown.read_text(encoding="utf-8")
    assert text.count("# Testprotokoll kleX") == 1
    assert text.index("## T04 ") < text.index("## T06 ")
    assert len(writer.data.read_text(encoding="utf-8").splitlines()) == 2


# T04 with a colour fan and with a grid card ------------------------------------------


def test_t04_lays_single_patches_after_a_patch_calibration(device):
    person = SimPerson("Prüferin")
    bench = device(person=person)
    assert bench.camera_calibrated_from_patches()  # the prepared device used single patches
    entry = run_check(bench, CHECKS["T04"])
    assert entry.result is Result.PASSED, (failed(entry), entry.notes)
    assert "einzelne Farbfelder" in dict(entry.facts)["Referenz"]
    (_, rows), *_ = entry.tables
    assert len(rows) == Settings().camera.repeat_patches
    assert all(row["Abweichung Delta E"] < 2.0 for row in rows)
    # The person was asked for each patch by name, one after the other.
    laid = [line for line in person.transcript if "an den Messort legen" in line]
    assert len(laid) == len(rows)
    assert all(row["Name"] in text for row, text in zip(rows, laid, strict=True))


def test_t04_keeps_the_card_way_after_a_card_calibration(device):
    person = SimPerson("Prüferin")
    bench = device(person=person)
    c = bench.controller
    c.start_camera_calibration()
    bench.hw.world.scene = CardScene(c.card)
    c.capture_camera_calibration()
    bench.done()
    c.save_calibration()
    assert not bench.camera_calibrated_from_patches()

    entry = run_check(bench, CHECKS["T04"])
    assert entry.result is Result.PASSED, (failed(entry), entry.notes)
    assert "Raster" in dict(entry.facts)["Referenz"]
    assert not any("an den Messort legen" in line for line in person.transcript)


def test_t04_always_lays_patches_when_the_reference_is_a_list(device):
    bench = device()
    c = bench.controller
    c.start_camera_calibration()
    bench.hw.world.scene = CardScene(c.card)
    c.capture_camera_calibration()
    bench.done()
    c.save_calibration()
    # The team's fan: named patches in one row, no grid a frame could show.
    fan = ReferenceCard("Farbfächer", 1, len(c.card.patches), c.card.patches)
    fan.save(bench.settings.paths.reference_card)
    bench.restart()
    assert bench.controller.card.rows == 1 and bench.camera_calibrated_from_patches()
    entry = run_check(bench, CHECKS["T04"])
    assert entry.result is Result.PASSED, (failed(entry), entry.notes)
    assert dict(entry.facts)["Referenz"].startswith("Farbfächer, einzelne Farbfelder")


def test_t04_fails_when_the_captures_scatter(device):
    bench = device()
    bench.restart({"camera": {"repeat_delta_e": 0.01}})
    entry = run_check(bench, CHECKS["T04"])
    assert entry.result is Result.FAILED and failed(entry)


# Tests that must fail -------------------------------------------------------------


def test_t03_fails_with_a_wrong_pump_calibration(device):
    bench = device()
    good = bench.pump_calibration()
    # Pump 2 delivers a tenth less than the software believes.
    flows = list(good.flow_ml_per_s)
    flows[1] *= 1.1
    wrong = PumpCalibration(tuple(flows), good.afterflow_ml)
    bench.db.save_calibration(CalibrationKind.PUMP, wrong.to_dict())
    bench.restart()

    entry = run_check(bench, CHECKS["T03"])
    assert entry.result is Result.FAILED
    assert [text.split(":")[0] for text in failed(entry)] == ["Pumpe 2 (Magenta)"]
    # The test only measures: the stored calibration is still the one from before.
    assert bench.pump_calibration().flow_ml_per_s == wrong.flow_ml_per_s


def test_t05_fails_when_the_sensor_scatters(device):
    bench = device()
    bench.restart({"sensor": {"repeat_delta_e": 0.01}})
    entry = run_check(bench, CHECKS["T05"])
    assert entry.result is Result.FAILED and len(failed(entry)) == 2


class _SlowPerson(SimPerson):
    """Never reacts to «JETZT»: the emergency stop is not pressed."""

    def now(self, text, act=None, delay_s=0.0):
        if "drücken" not in text:
            super().now(text, act, delay_s)


def test_t11_fails_when_nobody_presses_the_emergency_stop(device):
    bench = device(person=_SlowPerson())
    entry = run_check(bench, CHECKS["T11"])
    assert entry.result is Result.FAILED
    assert len(failed(entry)) == 2 and all("rechtzeitig" in text for text in failed(entry))
    assert bench.controller.status().state is State.IDLE


def test_t12_fails_when_a_fault_is_not_noticed(device):
    class Careless(SimPerson):
        def now(self, text, act=None, delay_s=0.0):
            pass  # the sensor stays plugged in

    bench = device(person=Careless())
    bench.steps = frozenset({"sensor"})
    entry = run_check(bench, CHECKS["T12"])
    assert entry.result is Result.FAILED
    assert bench.controller.status().state is State.IDLE


def test_t12_fails_when_the_dashboard_stays_connected(device):
    class Stays(SimPerson):
        def now(self, text, act=None, delay_s=0.0):
            pass  # the WLAN is never switched off

    bench = device(person=Stays())
    bench.steps = frozenset({"dashboard"})
    entry = run_check(bench, CHECKS["T12"])
    assert entry.result is Result.FAILED
    assert bench.controller.status().state is State.IDLE
    # Back on instant time and without heartbeat monitoring, as the other tests expect.
    assert bench.settings.control.heartbeat_timeout_s == 0.0
    assert bench.hw.clock.speed == 0


def test_t13_measures_the_delay_of_the_live_status(device):
    bench = device()
    entry = run_check(bench, CHECKS["T13"])
    assert entry.result is Result.PASSED, (failed(entry), entry.notes)
    facts = dict(entry.facts)
    assert facts["Adresse des Dashboards"].startswith("http://127.0.0.1:")
    assert int(facts["Statusmeldungen am Messanschluss"]) >= 3
    assert float(facts["Grösste Verzögerung einer Statusmeldung"].split()[0]) < 1000
    (criterion,) = [c for c in entry.criteria if c.setting]
    assert criterion.setting == "protokoll.status_delay_s" and criterion.limit == "1 s"


def test_t12_jammed_stirrer_step_passes_and_fails_when_nothing_sticks(device):
    bench = device()
    bench.steps = frozenset({"ausgang"})
    entry = run_check(bench, CHECKS["T12"])
    assert entry.result is Result.PASSED, (failed(entry), entry.notes)
    assert len(entry.criteria) == 5
    assert (
        "Not-Aus drücken"
        in dict(entry.facts)["Rührer lässt sich nicht abschalten (nur Simulator): Anzeige"]
    )

    class NothingSticks(SimPerson):
        def now(self, text, act=None, delay_s=0.0):
            if "klemmt" not in text:
                super().now(text, act, delay_s)

    bench = device(person=NothingSticks())
    bench.steps = frozenset({"ausgang"})
    entry = run_check(bench, CHECKS["T12"])
    assert entry.result is Result.FAILED
    assert bench.controller.status().state is State.IDLE
    assert not bench.hw.world.output_jammed(Component.STIRRER)


def test_t12_steps_can_be_run_alone(device):
    bench = device()
    bench.steps = frozenset({"kamera"})
    entry = run_check(bench, CHECKS["T12"])
    assert entry.result is Result.PASSED
    assert all(c.text.startswith("Kamera") for c in entry.criteria)


def test_uncalibrated_device_is_reported_as_not_run(tmp_path):
    settings = Settings().with_overrides({"paths": {"data_dir": str(tmp_path)}})
    bench = Bench(settings, Database(":memory:"), SimPerson())
    bench.start()
    try:
        writer = ProtocolWriter(tmp_path / "protokoll")
        entry = run_check(bench, CHECKS["T07"], writer)
        assert entry.result is Result.NOT_RUN
        assert "Pumpenkalibrierung" in entry.notes[0] and "Mischmodell" in entry.notes[0]
        assert "nicht durchgeführt" in writer.markdown.read_text(encoding="utf-8")
        # T02 needs no calibration and runs on the bare device.
        assert run_check(bench, CHECKS["T02"]).result is Result.PASSED
    finally:
        bench.stop()


def test_a_test_that_breaks_leaves_the_device_in_leerlauf(device):
    bench = device()

    def broken(bench, entry):
        bench.controller.start_data_capture(series="kaputt")
        raise RuntimeError("boom")

    check = type(CHECKS["T05"])("T99", "Kaputt", "-", broken)
    entry = run_check(bench, check)
    assert entry.result is Result.FAILED and "boom" in entry.notes[0]
    assert bench.controller.status().mode is Mode.NONE


# The person on the console ----------------------------------------------------------


def test_console_person_asks_until_the_answer_is_usable():
    answers = iter(["", "abc", "-3", "19,6", "x", "J", "nein"])
    said = []
    person = ConsolePerson("Niklas", ask=lambda prompt: next(answers), say=said.append)
    person.do("Becher einsetzen")
    assert person.read("Menge", truth=None) == pytest.approx(19.6)
    assert person.see("Steht alles?", truth=None) is True
    assert person.see("Steht alles?", truth=None) is False
    person.now("Not-Aus drücken!")
    assert any("JETZT" in line for line in said)


# Forms and command line ---------------------------------------------------------------


def test_forms_cover_the_tests_without_software():
    assert list(FORMS) == ["T01", "T10", "T16", "T18", "T19", "T20"]
    assert not set(FORMS) & set(CHECKS)
    for form in FORMS.values():
        text = form.to_markdown()
        assert "### Durchführung" in text and "### Bestehenskriterium" in text
        assert "ß" not in text and "—" not in text


def test_forms_document_is_up_to_date():
    document = Path(__file__).parent.parent / "docs" / "testformulare.md"
    assert document.read_text(encoding="utf-8") == all_forms_markdown()


def test_command_line_lists_and_refuses(capsys):
    assert main(["liste"]) == 0
    out = capsys.readouterr().out
    assert all(test_id in out for test_id in (*CHECKS, *FORMS))
    assert main(["T99"]) == 2
    assert "Unbekannter Test" in capsys.readouterr().err


def test_command_line_writes_a_form(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("KLEX_HW", "sim")
    assert main(["t01", "--wer", "Dijar", "--ausgabe", str(tmp_path)]) == 0
    text = (tmp_path / "testprotokoll.md").read_text(encoding="utf-8")
    assert "## T01 Verkabelung" in text
    data = json.loads((tmp_path / "testprotokoll.jsonl").read_text(encoding="utf-8"))
    assert data["result"] == "von Hand auszufüllen" and data["operator"] == "Dijar"
    assert main(["formulare", "--ausgabe", str(tmp_path)]) == 0
    assert (tmp_path / "testformulare.md").read_text(encoding="utf-8") == all_forms_markdown()


def test_command_line_runs_a_test_on_a_fresh_simulated_device(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("KLEX_HW", "sim")
    monkeypatch.setenv("KLEX_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("KLEX_CONFIG", raising=False)
    code = main(["T04", "--wer", "Dijar", "--optik", "path"])
    assert code == 0
    out = capsys.readouterr().out
    assert "Ergebnis T04: bestanden" in out
    folder = tmp_path / "data" / "protokoll"
    assert "Simulator, Optik «path»" in (folder / "testprotokoll.md").read_text(encoding="utf-8")
    # The simulated device lived in a temporary folder, not in the data directory.
    assert not (tmp_path / "data" / "klex.sqlite3").exists()
    assert main(["T12", "--schritt", "pumpe"]) == 2
