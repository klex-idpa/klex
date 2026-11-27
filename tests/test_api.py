"""Web server: every endpoint, refused commands, live status, export."""

from __future__ import annotations

import csv
import io
import threading
import time
from pathlib import Path

import pytest
from controlkit import RECIPE, Rigs, ScriptedOptimizer
from fastapi.testclient import TestClient

from klex.api import server
from klex.api.app import STATIC_DIR, create_app
from klex.api.commands import COMMANDS
from klex.api.db import CalibrationKind, Database
from klex.color.reference import ReferenceCard
from klex.config import Settings
from klex.control import Command, Controller, State
from klex.hal.interfaces import Component, Hardware

TARGET_HEX = "#b9a26a"


@pytest.fixture
def rigs():
    rigs = Rigs()
    yield rigs
    rigs.close()


def serve(rig) -> TestClient:
    return TestClient(create_app(rig.controller))


@pytest.fixture
def rig(rigs):
    return rigs.make()


@pytest.fixture
def client(rig):
    with serve(rig) as client:
        yield client


def command(client: TestClient, name: str, body: dict | None = None):
    return client.post(f"/api/commands/{name}", json=body or {})


def state(client: TestClient) -> str:
    return client.get("/api/status").json()["state"]


def table(text: str) -> list[dict[str, str]]:
    assert text.startswith("﻿")
    return list(csv.DictReader(io.StringIO(text.lstrip("﻿")), delimiter=";"))


def mix(rig, client: TestClient, hex_: str = TARGET_HEX) -> dict:
    assert command(client, "set_target", {"hex": hex_}).status_code == 200
    rig.wait()
    assert command(client, "start_mix").status_code == 200
    rig.wait()
    return client.get("/api/status").json()


# Status, info, commands ----------------------------------------------------------


def test_every_controller_command_has_a_route():
    assert set(COMMANDS) == {c.value for c in Command}


def test_status_and_info(client):
    status = client.get("/api/status").json()
    assert status["state"] == "Leerlauf" and status["busy"] is False
    assert "set_target" in status["allowed_commands"]
    info = client.get("/api/info").json()
    assert info["simulated"] is True
    assert [c["label"] for c in info["channels"]] == [
        "Cyan",
        "Magenta",
        "Gelb",
        "Schwarz",
        "Wasser",
    ]
    assert info["limits"]["delta_e_limit"] == Settings().mixing.delta_e_limit
    assert info["limits"]["max_rounds"] == Settings().mixing.max_rounds
    assert len(info["card"]["patches"]) == 24
    assert set(info["commands"]) == set(COMMANDS)
    assert info["end_reason_text"]["reached"] == "Zielfarbe erreicht"


NOT_ALLOWED_IN_IDLE = {
    "select_colour": {"index": 0},
    "start_mix": {},
    "abort": {},
    "acknowledge": {},
    "reset": {},
    "add_data_point": {},
    "measure_cup": {},
    "confirm_cup_change": {},
    "run_pump_calibration": {},
    "enter_pump_amount": {"measured_ml": 20.0},
    "capture_camera_calibration": {},
    "capture_flat_frame": {},
    "skip_flat_frame": {},
    "capture_patch": {},
    "remove_patch": {"patch": 0},
    "finish_patch_calibration": {},
    "measure_sensor_step": {},
    "save_calibration": {},
    "end_session": {},
}

ALLOWED_IN_IDLE = {
    "capture": {},
    "set_target": {"hex": TARGET_HEX},
    "start_data_capture": {},
    "start_selftest": {},
    "retrain_model": {},
    "start_pump_calibration": {"channel": 0},
    "start_camera_calibration": {},
    "start_patch_calibration": {},
    "start_sensor_calibration": {},
}


def test_the_two_lists_cover_every_command():
    assert set(NOT_ALLOWED_IN_IDLE) | set(ALLOWED_IN_IDLE) == set(COMMANDS)


@pytest.mark.parametrize("name", sorted(NOT_ALLOWED_IN_IDLE))
def test_a_command_that_is_not_allowed_is_refused_and_moves_nothing(rig, client, name):
    before = client.get("/api/status").json()
    response = command(client, name, NOT_ALLOWED_IN_IDLE[name])
    assert response.status_code == 409
    assert "nicht möglich" in response.json()["detail"]
    rig.wait()
    after = client.get("/api/status").json()
    assert after["state"] == "Leerlauf" and after["mode"] == "none"
    assert after["allowed_commands"] == before["allowed_commands"]
    world = rig.hw.world
    assert world.pump_flowing() is None and not world.stirrer_turning()
    assert world.total_volume() == 0.0


@pytest.mark.parametrize("name", sorted(ALLOWED_IN_IDLE))
def test_a_command_that_is_allowed_is_passed_on(rig, client, name):
    response = command(client, name, ALLOWED_IN_IDLE[name])
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True and "state" in body["status"]
    rig.wait()


def test_unknown_command_and_unknown_address(client):
    assert command(client, "explode").status_code == 404
    assert client.get("/api/nothing").status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"hex": "#12"},
        {"hex": "#b9a26a", "rgb": [1, 2, 3]},
        {"rgb": [1, 2]},
        {"rgb": [1.5, 2, 3]},
        {"lab": [120, 0, 0]},
        {"lab": [50, 0, 300]},
        {"hex": "#b9a26a", "extra": 1},
    ],
)
def test_an_invalid_target_is_rejected_with_a_text(rig, client, body):
    response = command(client, "set_target", body)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert state(client) == "Leerlauf"


@pytest.mark.parametrize(
    ("body", "source"),
    [({"hex": "b9a26a"}, "hex"), ({"rgb": [185, 162, 106]}, "rgb"), ({"lab": [67, 1, 32]}, "lab")],
)
def test_the_target_can_be_entered_as_hex_rgb_or_cielab(rig, client, body, source):
    assert command(client, "set_target", body).status_code == 200
    status = rig.wait().to_dict()
    assert status["state"] == "Rezept" and status["target_source"] == source
    assert status["target"]["L"] == pytest.approx(67, abs=1.0)
    assert status["recipe"]["volumes_ml"] == list(RECIPE)
    assert "start_mix" in status["allowed_commands"]


@pytest.mark.parametrize(
    ("name", "body"),
    [
        ("select_colour", {"index": "0"}),
        ("start_pump_calibration", {}),
        ("start_pump_calibration", {"channel": 1.5}),
        ("enter_pump_amount", {"measured_ml": "viel"}),
        ("add_data_point", {"additions_ml": [1, 2, 3]}),
        ("start_selftest", {"targets": "drei"}),
        ("start_mix", {"force": True}),
    ],
)
def test_wrong_arguments_never_reach_the_controller(rig, client, name, body):
    assert command(client, name, body).status_code == 422
    assert state(client) == "Leerlauf"


# Mixing over HTTP (F50, F22, F05, F45) -------------------------------------------


def test_a_full_mixing_run_and_its_protocol(rig, client):
    status = mix(rig, client)
    assert status["state"] == "Fertig" and status["end_reason"] is not None
    assert status["history"] and status["history"][0]["measured"]["hex"].startswith("#")
    assert "reset" in status["allowed_commands"]
    run_id = status["run_id"]

    runs = client.get("/api/runs").json()["runs"]
    assert runs[0]["id"] == run_id and runs[0]["target"]["hex"] == TARGET_HEX
    assert runs[0]["end_reason_text"] and len(runs[0]["rounds"]) == len(status["history"])
    one = client.get(f"/api/runs/{run_id}").json()
    assert one["rounds"][0]["cup_ml"] == status["history"][0]["cup_ml"]
    assert isinstance(one["events"], list)
    assert client.get("/api/runs/9999").status_code == 404
    assert client.get("/api/runs", params={"limit": 0}).status_code == 422

    assert command(client, "reset").status_code == 200
    assert state(client) == "Leerlauf"


def test_an_unreachable_target_is_shown_and_cannot_be_started(rigs):
    rig = rigs.make(optimizer=ScriptedOptimizer(reachable=False))
    with serve(rig) as client:
        command(client, "set_target", {"hex": "#ff0000"})
        status = rig.wait().to_dict()
        assert status["state"] == "Rezept"
        assert status["recipe"]["reachable"] is False and status["recipe"]["expected_delta_e"] > 10
        assert "nicht erreichbar" in status["message"]
        assert "start_mix" not in status["allowed_commands"]
        assert command(client, "start_mix").status_code == 409
        assert rig.hw.world.total_volume() == 0.0
        runs = client.get("/api/runs").json()["runs"]
        assert runs[0]["end_reason"] == "unreachable" and runs[0]["rounds"] == []


def test_abort_during_dosing_and_acknowledge(rig, client):
    command(client, "set_target", {"hex": TARGET_HEX})
    rig.wait()
    answers = []
    # One virtual second into the first pump run. The request is sent from the
    # clock, not from a status listener: a listener must never block.
    press = lambda: answers.append(command(client, "abort").status_code)  # noqa: E731
    rig.on_state(State.DOSE, lambda: rig.hw.clock.call_later(1.0, press))
    command(client, "start_mix")
    status = rig.wait().to_dict()
    assert answers == [200]
    assert status["state"] == "Abbruch" and status["end_reason"] == "user_abort"
    assert status["allowed_commands"] == ["acknowledge"]
    assert command(client, "start_mix").status_code == 409
    assert rig.hw.world.pump_flowing() is None

    assert command(client, "acknowledge").status_code == 200
    rig.wait()
    assert state(client) == "Leerlauf"
    kinds = [e["kind"] for e in client.get("/api/events").json()["events"]]
    assert kinds[:2] == ["acknowledge", "abort"]
    only = client.get("/api/events", params={"kind": "abort", "limit": 5}).json()["events"]
    assert [e["kind"] for e in only] == ["abort"] and only[0]["details"]["cup_ml"]


def test_emergency_stop_needs_release_and_acknowledge(rig, client):
    rig.hw.world.press_estop()
    status = rig.wait().to_dict()
    assert status["state"] == "Abbruch" and status["estop_pressed"] is True
    assert status["allowed_commands"] == []
    assert command(client, "acknowledge").status_code == 409
    rig.hw.world.release_estop()
    rig.wait()
    assert state(client) == "Abbruch"  # F62: releasing alone restarts nothing
    assert command(client, "acknowledge").status_code == 200
    rig.wait()
    assert state(client) == "Leerlauf"


# Modes and calibration over HTTP (F51, F52, F53) ----------------------------------


def test_data_capture_with_a_cup_change(rig, client):
    assert command(client, "start_data_capture", {"series": "t", "seed": 3}).status_code == 200
    points = 0
    while client.get("/api/status").json()["prompt"] != "cup_change":
        assert command(client, "add_data_point").status_code == 200
        rig.wait()
        points += 1
        assert points < 20
    status = client.get("/api/status").json()
    assert status["data_capture"]["points_in_cup"] == points
    assert status["prompt_text"]
    assert command(client, "add_data_point").status_code == 409  # locked until the cup is changed
    assert command(client, "confirm_cup_change").status_code == 200
    status = client.get("/api/status").json()
    assert status["data_capture"]["cup_number"] == 2 and status["cup_total_ml"] == 0
    assert rig.hw.world.total_volume() == 0.0  # the simulator helper swapped the cup
    assert command(client, "measure_cup").status_code == 409  # nothing in the cup yet
    assert command(client, "add_data_point", {"additions_ml": [2, 0, 0, 0, 8]}).status_code == 200
    rig.wait()
    # Measuring again stores nothing (T05, T09).
    assert command(client, "measure_cup", {"extra_stir_s": 5}).status_code == 200
    again = rig.wait().to_dict()
    assert len(again["last_channels"]) == 10 and again["last_measurement"]["hex"].startswith("#")
    assert command(client, "measure_cup", {"extra_stir_s": "lang"}).status_code == 422
    assert command(client, "end_session").status_code == 200

    data = client.get("/api/data-points", params={"limit": 2}).json()
    assert data["total"] == points + 1 and data["series"] == 2
    assert len(data["data_points"]) == 2
    assert data["data_points"][0]["source"] == "manual"
    assert data["data_points"][0]["series"] == "t-b2"
    by_series = client.get("/api/data-points", params={"series": "t-b1"}).json()
    assert by_series["total"] == points

    rows = table(client.get("/api/export/data-points.csv").text)
    assert len(rows) == points + 1
    assert rows[-1]["Quelle"] == "manual" and float(rows[-1]["Becher gesamt ml"]) > 9
    assert rows[0]["Kanal F1 415 nm"] != "" and rows[0]["Gemessen Hex"].startswith("#")


def test_random_data_capture_can_be_asked_for(rig, client):
    assert command(client, "start_data_capture", {"random": True, "seed": 1}).status_code == 200
    assert client.get("/api/status").json()["data_capture"]["source"] == "random"


def test_selftest_with_cup_change_and_summary(rig, client):
    assert command(client, "start_selftest", {"targets": 2}).status_code == 200
    status = rig.wait().to_dict()
    assert status["mode"] == "selftest" and status["prompt"] == "cup_change"
    assert len(status["selftest"]["patches"]) == 2
    for _ in range(2):
        assert command(client, "confirm_cup_change").status_code == 200
        rig.wait()
    status = client.get("/api/status").json()
    assert status["selftest"]["finished"] is True
    assert [r["rounds"] for r in status["selftest"]["results"]] == [1, 1]
    runs = client.get("/api/runs", params={"series": status["selftest"]["series"]}).json()["runs"]
    assert len(runs) == 2 and {r["mode"] for r in runs} == {"selftest"}
    assert command(client, "reset").status_code == 200
    assert state(client) == "Leerlauf"


def test_pump_calibration_flow(rig, client):
    before = client.get("/api/calibrations").json()["pump"]
    assert command(client, "start_pump_calibration", {"channel": 2}).status_code == 200
    for _ in range(2):
        assert command(client, "run_pump_calibration").status_code == 200
        status = rig.wait().to_dict()
        assert status["prompt"] == "enter_amount" and status["calibration"]["pending_run_s"]
        assert command(client, "run_pump_calibration").status_code == 409
        delivered = client.get("/api/sim").json()["cup_total_ml"]
        assert delivered > 1
        assert command(client, "enter_pump_amount", {"measured_ml": delivered}).status_code == 200
    info = client.get("/api/status").json()["calibration"]
    assert info["can_save"] and len(info["runs"]) == 2
    assert info["flow_ml_per_s"] == pytest.approx(rig.hw.world.true_flow_ml_per_s[2], rel=0.03)
    assert command(client, "save_calibration").status_code == 200

    pump = client.get("/api/calibrations").json()["pump"]
    assert pump["active_since"] != before["active_since"]
    assert pump["active"]["flow_ml_per_s"][2] == pytest.approx(info["flow_ml_per_s"])
    assert len(pump["history"]) == 2 and pump["unreadable"] is False
    # Only the pump that was calibrated again carries the new date.
    assert pump["channel_dates"][2] == pump["active_since"]
    assert pump["channel_dates"][0] == before["active_since"]


def test_sensor_and_camera_calibration_flows(rig, client):
    assert command(client, "start_sensor_calibration").status_code == 200
    assert command(client, "measure_sensor_step", {"patch": 3}).status_code == 409  # dark first
    for _ in range(2 + 6):
        assert command(client, "measure_sensor_step").status_code == 200
        rig.wait()
    assert command(client, "measure_sensor_step", {"patch": 20}).status_code == 200
    info = rig.wait().to_dict()["calibration"]
    assert info["patches_measured"] == [0, 1, 2, 3, 4, 5, 20] and info["can_save"]
    assert command(client, "save_calibration").status_code == 200
    sensor = client.get("/api/calibrations").json()["sensor"]
    assert sensor["active"]["n_patches"] == 7 and sensor["active"]["residual_delta_e"] < 5
    assert len(sensor["history"]) == 2

    assert command(client, "start_camera_calibration").status_code == 200
    assert command(client, "capture_camera_calibration").status_code == 200
    info = rig.wait().to_dict()["calibration"]
    assert info["can_save"] and info["residual_delta_e"] < 5
    assert command(client, "end_session").status_code == 200
    camera = client.get("/api/calibrations").json()["camera"]
    assert camera["active"]["residual_delta_e"] < 5 and len(camera["history"]) == 1


def test_calibrations_of_an_uncalibrated_device(rigs):
    rig = rigs.make(calibrated=False)
    with serve(rig) as client:
        data = client.get("/api/calibrations").json()
        for kind in ("pump", "camera", "sensor"):
            assert data[kind]["active_since"] is None and data[kind]["history"] == []
        assert data["pump"]["channel_dates"] == [None] * 5
        allowed = client.get("/api/status").json()["allowed_commands"]
        assert "capture" not in allowed and "start_data_capture" not in allowed


def test_model_and_retraining(rigs, tmp_path):
    rig = rigs.make(overrides={"paths": {"data_dir": str(tmp_path)}})
    with serve(rig) as client:
        model = client.get("/api/model").json()
        assert model["model"]["name"] == "absorption" and model["report"] is None
        assert model["data_points"] == 0 and model["min_data_points"] >= 5

        assert command(client, "retrain_model").status_code == 200
        status = rig.wait(60).to_dict()
        assert "zu wenig Datenpunkte" in status["message"] and status["state"] == "Leerlauf"

        command(client, "start_data_capture", {"seed": 0})
        for _ in range(3):
            while client.get("/api/status").json()["prompt"] != "cup_change":
                command(client, "add_data_point")
                rig.wait()
            command(client, "confirm_cup_change")
        command(client, "end_session")
        assert command(client, "retrain_model").status_code == 200
        status = rig.wait(120).to_dict()
        assert status["message"].startswith("Modell neu erstellt")
        assert status["model"]["fitted"] is True and status["model"]["training"] is False
        model = client.get("/api/model").json()
        assert model["model"]["fitted"] is True
        assert model["report"]["chosen"] in {v["name"] for v in model["report"]["variants"]}


# CSV export (F45, T15) ------------------------------------------------------------


def test_csv_export_of_runs_rounds_and_events(rigs):
    rig = rigs.make(optimizer=ScriptedOptimizer(corrections=[(0.0, 1.0, 0.0, 0.0, 2.0)]))
    with serve(rig) as client:
        first = mix(rig, client, "#703020")
        command(client, "reset")
        command(client, "set_target", {"hex": TARGET_HEX})
        rig.wait()
        command(client, "abort")  # discarded before the start

        response = client.get("/api/export/runs.csv")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/csv")
        assert 'filename="klex_vorgaenge_' in response.headers["content-disposition"]
        rows = table(response.text)
        assert len(rows) == len(first["history"]) == 2
        assert [r["Durchgang"] for r in rows] == ["1", "2"]
        assert {r["Vorgang"] for r in rows} == {str(first["run_id"])}
        assert rows[0]["Ziel Hex"] == "#703020" and rows[0]["Betriebsart"] == "Mischbetrieb"
        assert float(rows[0]["Rezept Cyan ml"]) == RECIPE[0]
        assert float(rows[1]["Dosiert Magenta ml"]) == pytest.approx(1.0, abs=0.2)
        assert float(rows[1]["Becher gesamt ml"]) > float(rows[0]["Becher gesamt ml"])
        assert rows[1]["Ergebnis Text"] and rows[0]["Zeitstempel Durchgang"]
        assert float(rows[1]["Delta E"]) == pytest.approx(first["last_delta_e"], abs=1e-3)

        one = table(client.get("/api/export/runs.csv", params={"run_id": first["run_id"]}).text)
        assert one == rows
        assert client.get("/api/export/runs.csv", params={"run_id": 999}).status_code == 404

        events = table(client.get("/api/export/events.csv").text)
        assert events[-1]["Art"] == "abort" and events[-1]["Meldung"]
        assert [int(e["Ereignis"]) for e in events] == sorted(int(e["Ereignis"]) for e in events)


def test_a_refused_run_has_one_line_in_the_export(rigs):
    rig = rigs.make(optimizer=ScriptedOptimizer(reachable=False))
    with serve(rig) as client:
        command(client, "set_target", {"hex": "#ff0000"})
        rig.wait()
        rows = table(client.get("/api/export/runs.csv").text)
        assert len(rows) == 1
        assert rows[0]["Ergebnis"] == "unreachable" and rows[0]["Durchgang"] == ""


# Live status (Q06, F63, T13) ------------------------------------------------------


def receive_until(ws, wanted, timeout: float = 5.0):
    """The first message for which ``wanted`` holds, and how long it took."""
    found: list[dict] = []

    def reader() -> None:
        while not found:
            message = ws.receive_json()
            if wanted(message):
                found.append(message)

    started = time.monotonic()
    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    thread.join(timeout)
    assert found, "no matching message arrived"
    return found[0], time.monotonic() - started


def test_a_status_change_arrives_over_the_websocket_within_a_second(rig, client):
    with client.websocket_connect("/api/ws") as ws:
        first, _ = receive_until(ws, lambda m: m["type"] == "status")
        assert first["status"]["state"] == "Leerlauf" and first["clients"] == 1
        assert first["sim"]["estop_pressed"] is False

        command(client, "set_target", {"hex": TARGET_HEX})
        message, took = receive_until(ws, lambda m: m["status"]["recipe"] is not None)
        assert message["status"]["state"] == "Rezept"
        assert took < 1.0

        # A change the device causes on its own, with no request from a browser.
        rig.hw.world.press_estop()
        message, took = receive_until(ws, lambda m: m["status"]["state"] == "Abbruch")
        assert (
            message["status"]["estop_pressed"] is True and message["sim"]["estop_pressed"] is True
        )
        assert took < 1.0


def test_every_state_of_a_run_is_pushed_in_order(rig, client):
    with client.websocket_connect("/api/ws") as ws:
        command(client, "set_target", {"hex": TARGET_HEX})
        rig.wait()
        command(client, "start_mix")
        seen: list[str] = []
        revisions: list[int] = []

        def done(message: dict) -> bool:
            seen.append(message["status"]["state"])
            revisions.append(message["status"]["revision"])
            return message["status"]["state"] == "Fertig"

        receive_until(ws, done, timeout=10.0)
        assert revisions == sorted(revisions)
        assert seen[-1] == "Fertig"


def test_the_heartbeat_of_any_open_dashboard_reaches_the_controller(rig, client, monkeypatch):
    beats = threading.Semaphore(0)
    monkeypatch.setattr(rig.controller, "heartbeat", beats.release)
    with client.websocket_connect("/api/ws") as one, client.websocket_connect("/api/ws") as two:
        message, _ = receive_until(one, lambda m: m["clients"] == 2)
        assert message["clients"] == 2
        one.send_json({"type": "heartbeat"})
        assert beats.acquire(timeout=2.0)
        two.send_json({"type": "heartbeat"})
        assert beats.acquire(timeout=2.0)
        two.send_json({"type": "something else"})
        assert not beats.acquire(timeout=0.2)
        # Both browsers get the same change.
        command(client, "start_camera_calibration")
        for ws in (one, two):
            receive_until(ws, lambda m: m["status"]["mode"] == "calibrate_camera")
    assert client.post("/api/heartbeat").json() == {"ok": True}
    assert beats.acquire(timeout=2.0)


def test_a_closed_dashboard_is_forgotten(rig, client):
    hub = client.app.state.hub
    with client.websocket_connect("/api/ws") as ws:
        receive_until(ws, lambda m: m["clients"] == 1)
        assert hub.clients == 1
    deadline = time.monotonic() + 2.0
    while hub.clients and time.monotonic() < deadline:
        time.sleep(0.01)
    assert hub.clients == 0


def test_display_and_dashboard_show_the_same_state(rig, client):
    """T13: what the status display shows is what the dashboard is told."""
    pairs = []

    def note(status) -> None:
        shown = rig.hw.display.current
        pairs.append(
            (
                status.state.value,
                shown.state,
                status.round,
                shown.round,
                status.reason_text,
                shown.reason,
            )
        )

    rig.controller.subscribe(note)
    final = mix(rig, client)
    assert len({p[0] for p in pairs}) >= 5  # Rezept, Dosieren, Rühren, Messen, Bewerten, Fertig
    for state_, shown_state, round_, shown_round, reason, shown_reason in pairs:
        assert shown_state == state_ and shown_round == round_ and shown_reason == reason
    shown = rig.hw.display.current
    assert shown.state == final["state"] == "Fertig"
    assert shown.delta_e == pytest.approx(final["last_delta_e"])
    assert f"{shown.round}/{shown.max_rounds}" == f"{final['round']}/{final['max_rounds']}"


# Simulator panel -------------------------------------------------------------------


def test_simulator_routes_act_on_the_virtual_world(rig, client):
    sim = client.get("/api/sim").json()
    assert sim["assist"] is True and sim["scene"] == "object" and sim["faults"] == {}

    assert client.post("/api/sim/estop", json={"pressed": True}).json()["estop_pressed"] is True
    rig.wait()
    assert state(client) == "Abbruch"
    client.post("/api/sim/estop", json={"pressed": False})
    command(client, "acknowledge")
    rig.wait()

    # An empty photo box is the user's to fix, not a fault.
    client.post("/api/sim/assist", json={"enabled": False})
    assert client.post("/api/sim/scene", json={"kind": "empty"}).json()["scene"] == "empty"
    command(client, "capture")
    status = rig.wait().to_dict()
    assert status["state"] == "Leerlauf" and "Fotobox" in status["message"]
    client.post("/api/sim/scene", json={"kind": "object", "colours": ["#aa3322", "#2255aa"]})
    command(client, "capture")
    status = rig.wait().to_dict()
    assert status["state"] == "Auswahl" and len(status["candidates"]) == 2
    assert command(client, "select_colour", {"index": 1}).status_code == 200
    assert rig.wait().to_dict()["target_source"] == "camera"
    command(client, "abort")
    assert (
        client.post("/api/sim/scene", json={"kind": "object", "colours": ["x"]}).status_code == 422
    )

    assert client.post("/api/sim/sensor", json={"patch": 4}).json()["under_sensor"] == 4
    assert client.post("/api/sim/sensor", json={"patch": 99}).status_code == 422
    assert client.post("/api/sim/sensor", json={"patch": None}).json()["under_sensor"] is None
    rig.hw.world.fill_cup((1, 0, 0, 0, 9))
    assert client.get("/api/sim").json()["cup_total_ml"] == 10
    assert client.post("/api/sim/cup").json()["cup_total_ml"] == 0

    faults = client.post("/api/sim/fault", json={"component": "sensor", "kind": "missing"}).json()
    assert faults["faults"] == {"sensor": "missing"}
    command(client, "set_target", {"hex": TARGET_HEX})
    rig.wait()
    command(client, "start_mix")
    status = rig.wait().to_dict()
    assert status["state"] == "Abbruch" and status["fault"]["source"] == "sensor"
    assert rig.hw.world.total_volume() == 0.0  # stopped before a pump ran (F63)
    assert client.post("/api/sim/fault", json={"component": "sensor"}).json()["faults"] == {}
    # STUCK follows from a jammed output (/api/sim/jam) and cannot be injected.
    stuck = client.post("/api/sim/fault", json={"component": "pumps", "kind": "stuck"})
    assert stuck.status_code == 422
    assert client.get("/api/sim").json()["faults"] == {}


def patch_flow(rig, client, name: str, body: dict | None = None) -> dict:
    assert command(client, name, body).status_code == 200
    return rig.wait(60).to_dict()


def test_camera_calibration_from_single_patches_with_the_simulated_user(rigs):
    """F11, F53: the whole flow of the colour fan over HTTP, hints included."""
    rig = rigs.make(calibrated=False)
    with serve(rig) as client:
        status = client.get("/api/status").json()
        assert status["camera_calibration_default"] == "patches"
        assert "capture" not in status["allowed_commands"]
        status = patch_flow(rig, client, "start_patch_calibration")
        assert status["mode"] == "calibrate_camera_patches" and status["prompt"] == "flat_frame"
        assert status["calibration"]["flat"] == "pending"
        assert command(client, "capture_patch").status_code == 409  # flat frame first

        # Something was left in the box: a hint, no fault, and the step repeats.
        assert client.post("/api/sim/mishap", json={"kind": "flat"}).json()["mishap"] == "flat"
        status = patch_flow(rig, client, "capture_flat_frame")
        assert status["message"].startswith("Das Weissbild ist nicht brauchbar")
        assert status["state"] == "Leerlauf" and status["fault"] is None
        assert status["calibration"]["flat"] == "pending"
        assert client.get("/api/sim").json()["mishap"] is None  # happens once
        status = patch_flow(rig, client, "capture_flat_frame")
        assert status["message"] is None and status["calibration"]["flat"] == "done"
        assert client.get("/api/sim").json()["scene"] == "empty"

        # An overexposed strip is taken but does not count.
        client.post("/api/sim/mishap", json={"kind": "patch"})
        status = patch_flow(rig, client, "capture_patch")
        assert "überbelichtet" in status["message"] and status["fault"] is None
        assert status["calibration"]["patches"][0]["state"] == "saturated"
        assert status["calibration"]["usable"] == 0
        assert client.get("/api/sim").json()["scene"] == "overexposed"
        status = patch_flow(rig, client, "capture_patch", {"patch": 0})  # repeated
        assert status["calibration"]["patches"][0]["state"] == "ok"
        sim = client.get("/api/sim").json()
        assert sim["scene"] == "patch" and sim["scene_patch"] == 0

        # Out of order and removed again.
        status = patch_flow(rig, client, "capture_patch", {"patch": 23})
        assert status["calibration"]["patches_measured"] == [0, 23]
        assert command(client, "remove_patch", {"patch": 23}).status_code == 200
        assert command(client, "remove_patch", {"patch": 23}).status_code == 409
        assert command(client, "finish_patch_calibration").status_code == 409

        while client.get("/api/status").json()["calibration"]["next_patch"] is not None:
            status = patch_flow(rig, client, "capture_patch")
            assert status["message"] is None
        info = status["calibration"]
        assert info["usable"] == info["patches_total"] == 24 and info["can_finish"]
        assert "finish_patch_calibration" in status["allowed_commands"]
        assert "save_calibration" not in status["allowed_commands"]

        status = patch_flow(rig, client, "finish_patch_calibration")
        info = status["calibration"]
        assert info["saved"] and status["message"].startswith("Kamerakalibrierung gespeichert")
        assert info["residual_delta_e"] < 3 and info["max_delta_e"] >= info["residual_delta_e"]
        assert all(p["delta_e"] is not None for p in info["patches"])
        assert status["mode"] == "calibrate_camera_patches"  # stays open for repeats
        camera = client.get("/api/calibrations").json()["camera"]
        assert camera["active"]["way"] == "patches" and camera["active"]["n_patches"] == 24

        # Leaving puts the object back, and the calibration is in use.
        assert command(client, "end_session").status_code == 200
        assert client.get("/api/sim").json()["scene"] == "object"
        status = patch_flow(rig, client, "capture")
        assert status["state"] == "Auswahl" and len(status["candidates"]) == 4
        found = sorted(c["lab"]["L"] for c in status["candidates"])
        assert found == pytest.approx(sorted([49.6, 77.6, 44.2, 59.6]), abs=3.0)


def test_simulator_scenes_for_single_patches(rig, client):
    assert client.post("/api/sim/scene", json={"kind": "patch", "patch": 5}).json() == {
        **client.get("/api/sim").json(),
        "scene": "patch",
        "scene_patch": 5,
    }
    assert client.post("/api/sim/scene", json={"kind": "patch"}).status_code == 422
    assert client.post("/api/sim/scene", json={"kind": "patch", "patch": 99}).status_code == 422
    sim = client.post("/api/sim/scene", json={"kind": "overexposed"}).json()
    assert sim["scene"] == "overexposed" and sim["scene_patch"] is None
    assert client.post("/api/sim/mishap", json={"kind": "patch"}).json()["mishap"] == "patch"
    assert client.post("/api/sim/mishap", json={}).json()["mishap"] is None
    assert client.post("/api/sim/mishap", json={"kind": "fire"}).status_code == 422


def test_the_way_of_a_camera_calibration_is_only_named_if_the_record_tells(rig, client):
    # The rig stored its camera calibration without a note.
    camera = client.get("/api/calibrations").json()["camera"]
    assert "way" not in camera["active"] and camera["active"]["residual_delta_e"] < 5


def test_info_names_illuminant_and_observer_only_if_the_reference_states_them(rig, client):
    card = client.get("/api/info").json()["card"]
    assert card["illuminant"] == "D65" and card["observer"] == "2"
    assert card["observer_matches"] is True and card["is_list"] is False
    fan = ReferenceCard.from_stated(
        "RAL K7", 1, 4, rig.controller.card.patches[:4], illuminant="D50", observer="10"
    )
    rig.controller.card = fan
    card = client.get("/api/info").json()["card"]
    assert card["observer_matches"] is False and card["stated_for"] == "D50, 10°"
    assert card["is_list"] is True and len(card["patches"]) == 4
    # A list has no layout: it cannot be laid into the box as a card.
    assert client.post("/api/sim/scene", json={"kind": "card"}).status_code == 422
    assert client.post("/api/sim/scene", json={"kind": "patch", "patch": 3}).status_code == 200


def test_simulator_can_jam_an_output(rig, client):
    assert client.get("/api/sim").json()["jammed"] == []
    sim = client.post("/api/sim/jam", json={"component": "stirrer", "jammed": True}).json()
    assert sim["jammed"] == ["stirrer"] and rig.hw.world.output_jammed(Component.STIRRER)
    sim = client.post("/api/sim/jam", json={"component": "pumps", "jammed": True}).json()
    assert sim["jammed"] == ["pumps", "stirrer"]
    client.post("/api/sim/jam", json={"component": "stirrer", "jammed": False})
    assert (
        client.post("/api/sim/jam", json={"component": "pumps", "jammed": False}).json()["jammed"]
        == []
    )
    assert (
        client.post("/api/sim/jam", json={"component": "sensor", "jammed": True}).status_code == 422
    )


def test_without_the_helper_the_world_is_left_alone(rig, client):
    client.post("/api/sim/assist", json={"enabled": False})
    rig.hw.world.fill_cup((0, 0, 0, 0, 5))
    command(client, "start_data_capture")
    assert rig.hw.world.total_volume() == 5


def test_no_simulator_routes_on_a_device_that_is_not_simulated(rigs):
    rig = rigs.make(start=False)
    sim = rig.hw
    real = Hardware(
        clock=sim.clock,
        pumps=sim.pumps,
        stirrer=sim.stirrer,
        sensor=sim.sensor,
        camera=sim.camera,
        display=sim.display,
        estop=sim.estop,
        simulated=False,
    )
    controller = Controller(rig.settings, real, rig.db)
    controller.startup()
    try:
        with TestClient(create_app(controller)) as client:
            assert client.get("/api/info").json()["simulated"] is False
            assert client.get("/api/sim").status_code == 404
            for path in ("estop", "scene", "cup", "sensor", "fault", "assist", "mishap", "jam"):
                assert client.post(f"/api/sim/{path}", json={}).status_code in (404, 405)
            assert not any("/api/sim" in getattr(r, "path", "") for r in client.app.routes)
            assert command(client, "set_target", {"hex": TARGET_HEX}).status_code == 200
            with client.websocket_connect("/api/ws") as ws:
                message, _ = receive_until(ws, lambda m: m["type"] == "status")
                assert "sim" not in message
    finally:
        controller.shutdown()


# Dashboard files (F02) --------------------------------------------------------------


def test_the_built_dashboard_is_served(client):
    page = client.get("/")
    assert page.status_code == 200 and "<title>kleX</title>" in page.text
    assert page.headers["cache-control"] == "no-cache"
    assert client.get("/protokoll").text == page.text  # unknown paths give the app
    asset = next((STATIC_DIR / "assets").glob("index-*.js"))
    served = client.get(f"/assets/{asset.name}")
    assert served.status_code == 200 and "immutable" in served.headers["cache-control"]
    assert client.get("/assets/missing.js").status_code == 404
    assert "klex" not in client.get("/..%2F..%2F..%2Fpyproject.toml").text.split("<title>")[0]
    assert client.get("/docs").text == page.text  # no interactive docs: they need a CDN


def test_the_dashboard_loads_nothing_from_the_internet():
    """F02: the Pi has no internet, so every file has to come from the Pi."""
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    assert "http://" not in html and "https://" not in html and "//fonts" not in html
    for sheet in (STATIC_DIR / "assets").glob("*.css"):
        css = sheet.read_text(encoding="utf-8")
        assert "url(http" not in css and "@import" not in css
    assert list((STATIC_DIR / "assets").glob("*.woff2"))  # the font is part of the build


# Start-up (python -m klex.api) -------------------------------------------------------


def test_build_controller_for_the_simulator(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("KLEX_HW", "sim")
    monkeypatch.delenv("KLEX_SIM_SPEED", raising=False)
    settings = Settings().with_overrides({"paths": {"data_dir": str(tmp_path)}})
    controller = server.build_controller(settings, demo=True)
    try:
        assert (
            controller.hw.simulated
            and controller.hw.world.config.speed == settings.api.sim_default_speed
        )
        # Five real seconds, whatever the speed of the virtual clock.
        expected = settings.control.heartbeat_timeout_s * settings.api.sim_default_speed
        assert controller.settings.control.heartbeat_timeout_s == expected
        status = controller.startup()
        assert status.state is State.IDLE and rig_is_calibrated(status)
        assert controller.hw.world.total_volume() == 0.0  # seeding ran on a twin device
    finally:
        controller.shutdown()
    db = Database(settings.paths.database)
    assert {c.kind for c in db.list_calibrations()} == set(CalibrationKind)
    # The camera calibration of the demo comes from the default way: single patches.
    assert "single patches" in db.latest_calibration(CalibrationKind.CAMERA).note
    # A second start keeps what is there.
    assert server.seed_demo_calibrations(settings, db, controller.hw.world.config) is False


def rig_is_calibrated(status) -> bool:
    dates = status.calibrated
    return None not in (dates.pump, dates.camera, dates.sensor)


def test_build_controller_honours_the_speed_from_the_environment(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("KLEX_HW", "sim")
    monkeypatch.setenv("KLEX_SIM_SPEED", "0")
    monkeypatch.setenv("KLEX_SIM_OPTICS", "path")
    settings = Settings().with_overrides({"paths": {"data_dir": str(tmp_path)}})
    controller = server.build_controller(settings)
    assert controller.hw.world.config.speed == 0.0 and controller.hw.world.config.optics == "path"
    assert controller.settings.control.heartbeat_timeout_s == 0.0  # instant time: not watched
    assert Database(settings.paths.database).list_calibrations() == []  # no demo, no seeding


def test_the_demo_option_is_refused_on_the_real_device(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("KLEX_HW", "real")
    settings = Settings().with_overrides({"paths": {"data_dir": str(tmp_path)}})
    with pytest.raises(SystemExit):
        server.build_controller(settings, demo=True)


def test_api_settings_defaults():
    api = Settings().api
    assert api.port == 8000 and api.csv_delimiter == ";"
    assert api.heartbeat_interval_s < Settings().control.heartbeat_timeout_s / 2
