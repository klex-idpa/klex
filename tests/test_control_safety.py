from __future__ import annotations

import json
import time

import pytest
from controlkit import FAR_TARGET, RECIPE, Rigs

from klex.api.db import CalibrationKind, Database, EventKind, RunMode
from klex.color import ReferenceCard, default_card, total_ml
from klex.control import Command, CommandError, EndReason, State, core, texts
from klex.hal import Component, Fault, FaultKind
from klex.hal.sim import ObjectScene


@pytest.fixture
def rigs():
    rigs = Rigs()
    yield rigs
    rigs.close()


def start_far_mix(rig) -> None:
    rig.controller.set_target(FAR_TARGET)
    rig.wait()
    rig.controller.start_mix()


def assert_nothing_moves(rig) -> None:
    world = rig.hw.world
    assert world.pump_flowing() is None and rig.hw.pumps.running() is None
    assert not world.stirrer_turning() and not rig.hw.stirrer.is_on()
    assert not rig.hw.pumps.is_armed() and not rig.hw.stirrer.is_armed()
    before = world.cup_volumes()
    rig.hw.clock.advance(60.0)
    assert world.cup_volumes() == before


# Start and restart (F06, T02) --------------------------------------------------


def test_after_a_restart_no_pump_runs_without_a_command(rigs, tmp_path):
    db = Database(tmp_path / "klex.sqlite3")
    rig = rigs.make(db=db)
    start_far_mix(rig)
    assert rig.wait().state is State.DONE
    rig.controller.shutdown()
    # A run that never got its end: power was cut in the middle of it.
    lost = db.start_run(RunMode.MIX, FAR_TARGET)

    # Power on again: a new device object and a new controller on the old data.
    again = rigs.make(db=db, calibrated=False, start=False)
    assert again.hw.world.pump_flowing() is None  # before initialisation: no signal
    status = again.controller.startup()
    assert status.state is State.IDLE and not status.busy and status.run_id is None
    again.hw.clock.advance(120.0)
    assert again.hw.world.pump_flowing() is None and again.hw.pumps.running() is None
    assert not again.hw.world.stirrer_turning()
    assert again.hw.world.total_volume() == 0.0
    assert again.hw.display.current.state == "Leerlauf"
    # The stored calibrations are active again (F53).
    assert status.calibrated.pump is not None and status.calibrated.sensor is not None
    # The interrupted run is closed in the log instead of staying open for ever.
    assert db.get_run(lost).end_reason == EndReason.FAULT


def test_commands_before_startup_are_refused(rigs):
    rig = rigs.make(start=False)
    with pytest.raises(CommandError):
        rig.controller.set_target(FAR_TARGET)
    assert rig.controller.status().allowed_commands == ()


# Emergency stop (F60 to F62, T11) ----------------------------------------------


@pytest.mark.parametrize(("during", "delay"), [(State.DOSE, 2.0), (State.STIR, 4.0)])
def test_emergency_stop_freezes_the_run_until_acknowledged(rigs, during, delay):
    rig = rigs.make()
    c, world = rig.controller, rig.hw.world
    moving = []

    def press() -> None:
        moving.append((world.pump_flowing(), world.stirrer_turning()))
        world.press_estop()

    rig.on_state(during, lambda: rig.hw.clock.call_later(delay, press))
    start_far_mix(rig)
    status = rig.wait()

    # It really was pressed while the actuator was moving.
    assert moving == ([(0, False)] if during is State.DOSE else [(None, True)])
    assert status.state is State.ABORT and status.end_reason is EndReason.EMERGENCY_STOP
    assert status.estop_pressed and status.reason_text == "Not-Aus betätigt"
    assert status.allowed_commands == ()

    # Frozen: recipe, round, dosed amounts, last measurement (none yet).
    assert status.recipe.volumes_ml == RECIPE and status.round == 1
    assert status.last_measurement is None
    (frozen,) = status.history
    assert frozen.outcome is EndReason.EMERGENCY_STOP and frozen.measured is None
    assert frozen.cup_ml == status.cup_ml
    assert status.cup_ml == pytest.approx(world.cup_volumes(), abs=0.5)
    if during is State.DOSE:
        assert 0 < total_ml(status.cup_ml) < total_ml(RECIPE)
    else:
        assert total_ml(status.cup_ml) == pytest.approx(total_ml(RECIPE))

    # Logged, with the frozen run.
    (event,) = rig.db.list_events(kind=EventKind.EMERGENCY_STOP)
    assert event.run_id == status.run_id
    assert event.details["state"] == during.value and event.details["round"] == 1
    assert event.details["cup_ml"] == list(status.cup_ml)
    assert event.details["recipe_ml"] == list(RECIPE)
    run = rig.db.get_run(status.run_id)
    assert run.end_reason == EndReason.EMERGENCY_STOP and run.finished_at is not None
    (stored,) = rig.db.list_rounds(run.id)
    assert stored.outcome == EndReason.EMERGENCY_STOP and stored.dosed_ml == frozen.dosed_ml

    # Shown on the display.
    shown = rig.hw.display.current
    assert shown.state == "Abbruch" and shown.reason == "Not-Aus betätigt"
    assert_nothing_moves(rig)

    # Still pressed: no way out.
    with pytest.raises(CommandError):
        c.acknowledge()

    # Released: stays in Abbruch, nothing restarts on its own (F62).
    world.release_estop()
    status = rig.wait()
    assert status.state is State.ABORT and not status.estop_pressed
    assert status.allowed_commands == (Command.ACKNOWLEDGE,)
    assert status.cup_ml == frozen.cup_ml and status.recipe is not None
    assert_nothing_moves(rig)
    for refused in (c.start_mix, lambda: c.set_target(FAR_TARGET), c.reset, c.abort):
        with pytest.raises(CommandError):
            refused()
    assert_nothing_moves(rig)

    # Acknowledged: Leerlauf, armed, but still nothing moves without a command.
    c.acknowledge()
    status = rig.wait()
    assert status.state is State.IDLE and status.run_id is None and status.end_reason is None
    assert rig.hw.pumps.is_armed() and world.pump_flowing() is None
    assert len(rig.db.list_events(kind=EventKind.ACKNOWLEDGE)) == 1

    # And the device works again.
    world.empty_cup()
    start_far_mix(rig)
    assert rig.wait().state is State.DONE


def test_emergency_stop_in_leerlauf_also_needs_an_acknowledgement(rigs):
    rig = rigs.make()
    rig.hw.world.press_estop()
    status = rig.wait()
    assert status.state is State.ABORT and status.end_reason is EndReason.EMERGENCY_STOP
    assert len(rig.db.list_events(kind=EventKind.EMERGENCY_STOP)) == 1
    with pytest.raises(CommandError):
        rig.controller.set_target(FAR_TARGET)
    rig.hw.world.release_estop()
    rig.wait()
    rig.controller.acknowledge()
    assert rig.wait().state is State.IDLE


def test_start_with_the_emergency_stop_pressed(rigs):
    rig = rigs.make(start=False)
    rig.hw.world.press_estop()
    rig.controller.startup()
    status = rig.wait()
    assert status.state is State.ABORT and status.estop_pressed
    assert not rig.hw.pumps.is_armed()


# Faults (F63, T12) -------------------------------------------------------------


@pytest.mark.parametrize("kind", [FaultKind.MISSING, FaultKind.TIMEOUT])
def test_sensor_fault_during_a_run_stops_safely(rigs, kind):
    rig = rigs.make()
    c, world = rig.controller, rig.hw.world
    rig.on_state(State.STIR, lambda: world.inject_fault(Component.SENSOR, kind))
    start_far_mix(rig)
    status = rig.wait()

    assert status.state is State.ABORT and status.end_reason is EndReason.FAULT
    assert status.fault.source == "sensor" and status.fault.kind == kind.value
    assert "Farbsensor" in status.reason_text
    assert rig.hw.display.current.reason == status.reason_text
    assert_nothing_moves(rig)
    (event,) = rig.db.list_events(kind=EventKind.FAULT)
    assert event.run_id == status.run_id and event.details["fault"]["source"] == "sensor"
    assert rig.db.get_run(status.run_id).end_reason == EndReason.FAULT
    # What was dosed before the fault is not lost.
    assert total_ml(status.cup_ml) == pytest.approx(total_ml(RECIPE))

    # Acknowledged while the sensor is still gone: the fault stays visible and
    # the next run stops before a pump starts.
    c.acknowledge()
    status = rig.wait()
    assert status.state is State.IDLE
    assert [f.source for f in status.hardware_faults] == ["sensor"]
    world.empty_cup()
    start_far_mix(rig)
    status = rig.wait()
    assert status.state is State.ABORT and world.total_volume() == 0.0

    # Sensor back: usable again.
    world.clear_fault(Component.SENSOR)
    c.acknowledge()
    status = rig.wait()
    assert status.state is State.IDLE and status.hardware_faults == ()
    start_far_mix(rig)
    assert rig.wait().state is State.DONE


def test_missing_camera_stops_safely_and_the_device_stays_usable(rigs):
    rig = rigs.make()
    c, world = rig.controller, rig.hw.world
    world.inject_fault(Component.CAMERA, FaultKind.MISSING)
    c.capture()
    status = rig.wait()
    assert status.state is State.ABORT and status.end_reason is EndReason.FAULT
    assert status.fault.source == "camera" and "Kamera" in status.reason_text
    assert_nothing_moves(rig)
    assert len(rig.db.list_events(kind=EventKind.FAULT)) == 1

    world.clear_fault(Component.CAMERA)
    c.acknowledge()
    assert rig.wait().state is State.IDLE
    world.scene = ObjectScene(((FAR_TARGET, 1.0),), 0.5)
    c.capture()
    assert rig.wait().state is State.SELECT


def test_missed_heartbeat_stops_a_running_flow(rigs):
    rig = rigs.make(heartbeat=True)
    c = rig.controller
    timeout = rig.settings.control.heartbeat_timeout_s
    # While nothing runs, a silent dashboard is no fault.
    rig.hw.clock.advance(10 * timeout)
    assert c.status().state is State.IDLE

    start_far_mix(rig)  # and then never a sign of life again
    status = rig.wait()
    assert status.state is State.ABORT and status.end_reason is EndReason.FAULT
    assert status.fault.source == "dashboard" and status.fault.kind == "connection"
    assert "Dashboard" in status.reason_text
    assert_nothing_moves(rig)
    (event,) = rig.db.list_events(kind=EventKind.FAULT)
    assert event.run_id == status.run_id
    assert rig.db.get_run(status.run_id).end_reason == EndReason.FAULT

    # Connection back: acknowledge, and with regular signs of life the run completes.
    c.acknowledge()
    assert rig.wait().state is State.IDLE
    rig.hw.world.empty_cup()

    def alive() -> None:
        c.heartbeat()
        rig.hw.clock.call_later(1.0, alive)

    alive()
    start_far_mix(rig)
    status = rig.wait()
    assert status.state is State.DONE and status.end_reason is EndReason.NO_IMPROVEMENT


def test_watchdog_interrupts_a_pump_run_in_real_time(rigs, monkeypatch):
    # With a clock that follows real time the flow sits inside one long pump
    # run. Only the watchdog thread can end it when the dashboard goes silent.
    monkeypatch.setenv("KLEX_SIM_SPEED", "100")
    rig = rigs.make({"control": {"watchdog_interval_s": 0.02}}, calibrated=False, heartbeat=True)
    c = rig.controller
    c.start_pump_calibration(4)
    c.run_pump_calibration(60.0)
    status = rig.wait()
    assert status.state is State.ABORT and status.fault.source == "dashboard"
    assert rig.hw.world.pump_flowing() is None and not rig.hw.pumps.is_armed()
    assert 0 < rig.hw.world.total_volume() < 40.0  # far from the 60 ml of a full run


def test_empty_photo_box_is_not_a_fault(rigs):
    rig = rigs.make()
    rig.hw.world.scene = ObjectScene()
    rig.controller.capture()
    status = rig.wait()
    assert status.state is State.IDLE and "leer" in status.message
    assert status.allows(Command.SET_TARGET) and status.allows(Command.CAPTURE)
    assert rig.db.list_events(kind=EventKind.FAULT) == []


def test_stored_calibration_of_another_method_is_not_used(rigs):
    db = Database(":memory:")
    rig = rigs.make(db=db, start=False)
    for kind in (CalibrationKind.CAMERA, CalibrationKind.SENSOR):
        data = dict(db.latest_calibration(kind).data, method="something-older")
        db.save_calibration(kind, data)
    status = rig.controller.startup()
    assert status.state is State.IDLE
    assert status.calibrated.camera is None and status.calibrated.sensor is None
    assert status.calibrated.pump is not None
    assert not status.allows(Command.CAPTURE)
    assert status.allows(Command.START_CAMERA_CALIBRATION)


def started_without(rigs, component):
    """A device on which ``component`` did not answer when it was switched on."""
    db = Database(":memory:")
    rigs.make(db=db, start=False)  # only to have calibrations in the database
    rig = rigs.make(db=db, calibrated=False, start=False)
    rig.hw.world.inject_fault(component, FaultKind.MISSING)
    status = rig.controller.startup()
    assert status.state is State.IDLE
    assert [f.source for f in status.hardware_faults] == [component.value]
    return rig


@pytest.mark.parametrize("back_again", [False, True])
def test_camera_missing_at_start_surfaces_as_a_camera_fault(rigs, back_again):
    # F63: not as an internal error of the controller.
    rig = started_without(rigs, Component.CAMERA)
    c, world = rig.controller, rig.hw.world
    if back_again:
        world.clear_fault(Component.CAMERA)  # plugged in again, but never initialised
    c.capture()
    status = rig.wait()
    assert status.state is State.ABORT and status.end_reason is EndReason.FAULT
    assert status.fault.source == "camera" and status.fault.kind == "missing"
    assert status.reason_text == "Störung Kamera: keine Antwort"
    (event,) = [e for e in rig.db.list_events(kind=EventKind.FAULT) if e.details.get("state")]
    assert event.details["fault"]["source"] == "camera"

    world.clear_fault(Component.CAMERA)
    c.acknowledge()
    status = rig.wait()
    assert status.state is State.IDLE and status.hardware_faults == ()
    world.scene = ObjectScene(((FAR_TARGET, 1.0),), 0.5)
    c.capture()
    assert rig.wait().state is State.SELECT


@pytest.mark.parametrize("back_again", [False, True])
def test_sensor_missing_at_start_surfaces_as_a_sensor_fault_before_any_pump(rigs, back_again):
    rig = started_without(rigs, Component.SENSOR)
    c, world = rig.controller, rig.hw.world
    if back_again:
        world.clear_fault(Component.SENSOR)
    start_far_mix(rig)
    status = rig.wait()
    assert status.state is State.ABORT and status.end_reason is EndReason.FAULT
    assert status.fault.source == "sensor"
    assert status.reason_text == "Störung Farbsensor: keine Antwort"
    assert world.total_volume() == 0.0

    world.clear_fault(Component.SENSOR)
    c.acknowledge()
    assert rig.wait().hardware_faults == ()
    start_far_mix(rig)
    assert rig.wait().state is State.DONE


# An output that cannot be switched off (F60, F63) --------------------------------

PUMP_ALARM = (
    "Die Pumpen lassen sich nicht sicher abschalten. "
    "Sofort Not-Aus drücken und gedrückt lassen, bis der Fehler behoben ist. "
    "Der Becherinhalt ist unbekannt: Becher verwerfen."
)
STIRRER_ALARM = (
    "Der Rührer lässt sich nicht sicher abschalten. "
    "Sofort Not-Aus drücken und gedrückt lassen, bis der Fehler behoben ist."
)


def assert_only_acknowledge_is_offered_and_refused(rig, alarm: str) -> None:
    c = rig.controller
    status = c.status()
    assert status.state is State.ABORT and status.allowed_commands == (Command.ACKNOWLEDGE,)
    for refused in (c.start_mix, lambda: c.set_target(FAR_TARGET), c.capture, c.reset):
        with pytest.raises(CommandError):
            refused()
    with pytest.raises(CommandError) as caught:
        c.acknowledge()
    assert str(caught.value) == f"Quittieren ist noch nicht möglich. {alarm}".replace(
        " Der Becherinhalt ist unbekannt: Becher verwerfen.", ""
    )
    status = rig.wait()
    assert status.state is State.ABORT and rig.hw.display.current.state == "Abbruch"
    assert status.alarm_text == alarm and rig.hw.display.current.reason == alarm


def test_pump_that_cannot_be_switched_off_tells_the_user_to_press_the_emergency_stop(rigs):
    rig = rigs.make()
    c, world = rig.controller, rig.hw.world
    rig.on_state(
        State.DOSE, lambda: rig.hw.clock.call_later(2.0, lambda: world.jam_output(Component.PUMPS))
    )
    start_far_mix(rig)
    status = rig.wait()

    assert status.state is State.ABORT and status.end_reason is EndReason.FAULT
    assert status.fault.source == "pumps"
    assert status.unsafe_actuators == ("pumps",)
    assert status.alarm_text == status.reason_text == PUMP_ALARM
    assert rig.hw.display.current.reason == PUMP_ALARM
    # The pump really is still running, and the book says it cannot be trusted.
    assert world.pump_flowing() is not None
    assert status.cup_uncertain
    before = world.total_volume()
    rig.hw.clock.advance(30.0)
    assert world.total_volume() > before + 20.0

    alarms = [e for e in rig.db.list_events(kind=EventKind.FAULT) if e.message == PUMP_ALARM]
    assert len(alarms) == 1 and alarms[0].run_id == status.run_id
    assert alarms[0].details == {"unsafe_actuators": ["pumps"], "cup_uncertain": True}
    stop = next(e for e in rig.db.list_events(kind=EventKind.FAULT) if "state" in e.details)
    assert stop.details["cup_uncertain"] and stop.details["unsafe_actuators"] == ["pumps"]
    assert rig.db.get_run(status.run_id).end_reason == EndReason.FAULT
    json.dumps(status.to_dict())

    # Acknowledge while the output is jammed: refused, still Abbruch, nothing else offered.
    assert_only_acknowledge_is_offered_and_refused(rig, PUMP_ALARM)

    # The emergency stop cuts the power. Released too early, the pump runs again.
    world.press_estop()
    status = rig.wait()
    assert world.pump_flowing() is None and status.alarm_text == PUMP_ALARM
    assert status.allowed_commands == ()
    world.release_estop()
    rig.wait()
    assert world.pump_flowing() is not None
    assert_only_acknowledge_is_offered_and_refused(rig, PUMP_ALARM)
    assert (
        len([e for e in rig.db.list_events(kind=EventKind.FAULT) if e.message == PUMP_ALARM]) == 1
    )

    # Repaired: only now does an acknowledge lead back to Leerlauf.
    world.free_output(Component.PUMPS)
    c.acknowledge()
    status = rig.wait()
    assert status.state is State.IDLE and status.unsafe_actuators == ()
    assert status.alarm_text is None and not status.cup_uncertain and status.reason_text is None
    assert world.pump_flowing() is None and rig.hw.pumps.is_armed()
    assert rig.hw.display.current.state == "Leerlauf" and rig.hw.display.current.reason is None
    world.empty_cup()
    start_far_mix(rig)
    status = rig.wait()
    assert status.state is State.DONE and not status.cup_uncertain


def test_stirrer_that_cannot_be_switched_off(rigs):
    rig = rigs.make()
    c, world = rig.controller, rig.hw.world
    rig.on_state(
        State.STIR,
        lambda: rig.hw.clock.call_later(2.0, lambda: world.jam_output(Component.STIRRER)),
    )
    start_far_mix(rig)
    status = rig.wait()
    assert status.state is State.ABORT and status.end_reason is EndReason.FAULT
    assert status.unsafe_actuators == ("stirrer",)
    assert status.alarm_text == status.reason_text == STIRRER_ALARM
    assert world.stirrer_turning()
    # The pumps were stopped properly, so the book of the cup still holds.
    assert not status.cup_uncertain
    assert status.cup_ml == pytest.approx(world.cup_volumes(), abs=0.5)
    assert_only_acknowledge_is_offered_and_refused(rig, STIRRER_ALARM)

    world.free_output(Component.STIRRER)
    c.acknowledge()
    status = rig.wait()
    assert status.state is State.IDLE and status.alarm_text is None
    assert not world.stirrer_turning()


def test_failed_switch_off_is_found_after_a_user_abort_too(rigs):
    # safe_stop never raises. That it could not stop the pump only shows afterwards.
    rig = rigs.make()
    c, world = rig.controller, rig.hw.world

    def jam_and_abort() -> None:
        world.jam_output(Component.PUMPS)
        c.abort()

    rig.on_state(State.DOSE, lambda: rig.hw.clock.call_later(2.0, jam_and_abort))
    start_far_mix(rig)
    status = rig.wait()
    assert status.state is State.ABORT and world.pump_flowing() is not None
    assert status.unsafe_actuators == ("pumps",) and status.cup_uncertain
    assert status.alarm_text == PUMP_ALARM
    assert_only_acknowledge_is_offered_and_refused(rig, PUMP_ALARM)


def test_start_with_an_output_that_does_not_respond_is_not_leerlauf(rigs):
    rig = rigs.make(start=False)
    world = rig.hw.world
    rig.hw.stirrer.on()
    world.jam_output(Component.STIRRER)
    rig.controller.startup()
    status = rig.wait()
    assert status.state is State.ABORT and status.unsafe_actuators == ("stirrer",)
    assert status.alarm_text == STIRRER_ALARM and world.stirrer_turning()
    assert_only_acknowledge_is_offered_and_refused(rig, STIRRER_ALARM)
    world.free_output(Component.STIRRER)
    rig.controller.acknowledge()
    assert rig.wait().state is State.IDLE and not world.stirrer_turning()


# A reference that is a list of single patches --------------------------------------


def test_card_calibration_is_refused_for_a_list_of_single_patches(rigs):
    card = default_card()
    fan = ReferenceCard("RAL K7", rows=1, columns=len(card.patches), patches=card.patches)
    assert fan.is_list
    rig = rigs.make({"control": {"camera_calibration_default": "card"}}, calibrated=False, card=fan)
    c = rig.controller
    status = c.status()
    # Whatever the setting says: with a list only the patch flow makes sense.
    assert status.camera_calibration_default == "patches"
    assert not status.allows(Command.START_CAMERA_CALIBRATION)
    assert status.allows(Command.START_PATCH_CALIBRATION)
    with pytest.raises(CommandError) as caught:
        c.start_camera_calibration()
    assert str(caught.value) == (
        "Die geladene Referenz ist eine Liste einzelner Farbfelder ohne Raster. "
        "Bitte die Kamerakalibrierung mit Einzelfeldern verwenden."
    )
    assert c.status().mode.value == "none"
    c.start_patch_calibration()
    assert c.status().calibration.patches_total == len(card.patches)

    grid = rigs.make({"control": {"camera_calibration_default": "card"}}, calibrated=False)
    status = grid.controller.status()
    assert status.camera_calibration_default == "card"
    assert status.allows(Command.START_CAMERA_CALIBRATION)


# Only STUCK means "may still be running" ------------------------------------------


def test_every_fault_kind_and_part_has_a_german_text():
    assert set(texts.FAULT_KIND_TEXT) == set(FaultKind)
    assert set(texts.COMPONENT_TEXT) == set(Component)
    stuck = Fault(Component.PUMPS, FaultKind.STUCK, "could not be switched off")
    assert texts.fault_text(stuck) == "Störung Pumpen: lässt sich nicht abschalten"
    # A kind or part added later must never break the way into a safe stop.
    odd = Fault("thermometer", "smoke", "new")  # type: ignore[arg-type]
    assert texts.fault_text(odd) == "Störung unbekannte Komponente: unbekannter Fehler"
    assert texts.fault_text(object()) == "Störung unbekannte Komponente: unbekannter Fehler"


@pytest.mark.parametrize(
    ("component", "kind", "text"),
    [
        (Component.PUMPS, FaultKind.IO, "Störung Pumpen: fehlerhafte Antwort"),
        (Component.STIRRER, FaultKind.MISSING, "Störung Rührer: keine Antwort"),
    ],
)
def test_an_actuator_that_is_merely_faulty_is_an_ordinary_fault(rigs, component, kind, text):
    # F63: off, so no emergency stop instruction and the cup book still holds.
    rig = rigs.make()
    c, world = rig.controller, rig.hw.world
    world.inject_fault(component, kind)
    start_far_mix(rig)
    status = rig.wait()
    assert status.state is State.ABORT and status.end_reason is EndReason.FAULT
    assert status.fault.source == component.value and status.reason_text == text
    assert status.unsafe_actuators == () and status.alarm_text is None
    assert not status.cup_uncertain
    assert rig.hw.display.current.reason == text
    assert world.pump_flowing() is None and not world.stirrer_turning()
    assert all("Not-Aus drücken" not in e.message for e in rig.db.list_events())

    # Acknowledge is possible once it takes up service again, not before.
    with pytest.raises(CommandError) as caught:
        c.acknowledge()
    assert str(caught.value) == f"Quittieren ist noch nicht möglich: {text}."
    status = rig.wait()
    assert status.state is State.ABORT and status.allowed_commands == (Command.ACKNOWLEDGE,)
    world.clear_fault(component)
    c.acknowledge()
    status = rig.wait()
    assert status.state is State.IDLE and status.hardware_faults == ()
    start_far_mix(rig)
    assert rig.wait().state is State.DONE


def test_an_actuator_missing_at_start_is_abbruch_without_the_alarm(rigs):
    rig = rigs.make(start=False)
    rig.hw.world.inject_fault(Component.PUMPS, FaultKind.MISSING)
    status = rig.controller.startup()
    status = rig.wait()
    assert status.state is State.ABORT and status.fault.source == "pumps"
    assert status.alarm_text is None and not status.cup_uncertain
    rig.hw.world.clear_fault(Component.PUMPS)
    rig.controller.acknowledge()
    assert rig.wait().state is State.IDLE


# Fault handling that fails itself ---------------------------------------------------


def test_a_failure_while_handling_a_stop_still_ends_in_a_safe_abbruch(rigs, monkeypatch):
    rig = rigs.make()
    c, world = rig.controller, rig.hw.world

    def broken(*_args, **_kwargs):
        raise RuntimeError("bug in the stop handling")

    monkeypatch.setattr(c, "_finalise_stop", broken)
    rig.on_state(State.STIR, lambda: world.inject_fault(Component.SENSOR, FaultKind.MISSING))
    start_far_mix(rig)
    status = rig.wait()  # returns: the worker is alive and nothing is left pending
    assert status.state is State.ABORT and status.end_reason is EndReason.FAULT
    assert not status.stopping and status.allowed_commands == (Command.ACKNOWLEDGE,)
    assert world.pump_flowing() is None and not world.stirrer_turning()
    assert not rig.hw.pumps.is_armed() and not rig.hw.stirrer.is_armed()
    assert rig.db.get_run(status.run_id).end_reason == EndReason.FAULT
    assert any(e.details and "bug in the stop handling" in e.details.get("error", "")
               for e in rig.db.list_events(kind=EventKind.FAULT))  # fmt: skip

    monkeypatch.undo()
    world.clear_fault(Component.SENSOR)
    c.acknowledge()
    assert rig.wait().state is State.IDLE
    world.empty_cup()
    start_far_mix(rig)
    assert rig.wait().state is State.DONE


def test_a_failure_while_naming_a_fault_still_stops(rigs, monkeypatch):
    # The case of S4g: building the fault text raised and took the worker down.
    rig = rigs.make()
    world = rig.hw.world

    def broken(_fault):
        raise KeyError("no text")

    monkeypatch.setattr(core, "fault_info", broken)
    rig.on_state(State.STIR, lambda: world.inject_fault(Component.SENSOR, FaultKind.MISSING))
    start_far_mix(rig)
    status = rig.wait()
    assert status.state is State.ABORT and status.end_reason is EndReason.FAULT
    assert not world.stirrer_turning() and world.pump_flowing() is None
    assert status.allowed_commands == (Command.ACKNOWLEDGE,)


def test_the_watchdog_survives_a_failing_check(rigs, monkeypatch):
    rig = rigs.make({"control": {"watchdog_interval_s": 0.01}}, heartbeat=True)
    c = rig.controller
    calls = []

    def flaky() -> bool:
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("once")
        return False

    monkeypatch.setattr(c, "_heartbeat_lost", flaky)
    deadline = time.monotonic() + 5.0
    while len(calls) < 3 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(calls) >= 3 and c._watchdog.is_alive()
