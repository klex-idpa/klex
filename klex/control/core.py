"""Machinery of the controller: worker thread, safe stop, status, basic steps.

Threading in short:

* One worker thread executes flows. It is the only thread that commands
  actuators, and it never holds the controller lock while it talks to the
  hardware or waits.
* Commands come from any thread. They check under the lock whether they are
  allowed, hand the work to the worker and return at once.
* A stop (user abort, emergency stop, fault) may be requested from any thread
  with ``_trip``. It switches the actuators off immediately. The bookkeeping
  (cup content, database, state Abbruch) is done by the worker, after the
  interrupted flow has unwound, so that an interrupted dose is still counted.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import numpy as np

from klex.api.db import CalibrationKind, Database, EventKind
from klex.color.lab import Lab
from klex.color.mix import EMPTY, Volumes, as_volumes, total_ml
from klex.color.model import MixingModel, create_mixing_model
from klex.color.optimizer import Optimizer, Recipe, create_optimizer
from klex.color.reference import ReferenceCard, load_reference_card
from klex.color.sensor_calibration import (
    SensorCalibration,
    SensorCalibrator,
    create_sensor_calibrator,
)
from klex.config import Settings
from klex.control import texts
from klex.control.machine import GuardedActuators, StateMachine
from klex.control.sessions import Session
from klex.control.state import EndReason, State
from klex.control.status import (
    CalibrationDates,
    CalibrationInfo,
    Command,
    DataCaptureInfo,
    FaultInfo,
    Mode,
    ModelInfo,
    Prompt,
    RoundInfo,
    SelftestInfo,
    Status,
    plain,
)
from klex.hal.interfaces import (
    N_SENSOR_VALUES,
    Component,
    DisplayStatus,
    Fault,
    FaultKind,
    Hardware,
    HardwareError,
    HardwareFault,
    SafetyViolation,
    SensorReading,
    average_readings,
)
from klex.hal.pump_calibration import PumpCalibration
from klex.vision.api import CameraCalibration, DominantColour, Vision, create_vision

log = logging.getLogger(__name__)

StatusListener = Callable[[Status], None]

ACTUATORS = (Component.PUMPS, Component.STIRRER)
"""The parts that move something. A fault of one of them means its output may
still be on (F63): the hardware interface has no way to say more than that."""

ACTUATOR_PARTS = (Component.PUMPS, Component.STIRRER, Component.SENSOR, Component.ESTOP)
"""What has to answer before a flow may dose (F63)."""


class CommandError(Exception):
    """A command was refused. The message is German and meant for the user."""


class _Stop(Exception):
    """Unwinds a flow after a stop was requested. Never leaves the worker."""


@dataclass(frozen=True)
class _StopRequest:
    reason: EndReason  # USER_ABORT, EMERGENCY_STOP or FAULT
    text: str
    fault: FaultInfo | None = None


_EVENT_KIND = {
    EndReason.USER_ABORT: EventKind.ABORT,
    EndReason.EMERGENCY_STOP: EventKind.EMERGENCY_STOP,
    EndReason.FAULT: EventKind.FAULT,
}


def fault_info(fault: Fault) -> FaultInfo:
    return FaultInfo(fault.component.value, fault.kind.value, texts.fault_text(fault), str(fault))


class Core:
    def __init__(
        self,
        settings: Settings,
        hw: Hardware,
        db: Database,
        *,
        vision: Vision | None = None,
        model: MixingModel | None = None,
        optimizer: Optimizer | None = None,
        calibrator: SensorCalibrator | None = None,
        card: ReferenceCard | None = None,
    ) -> None:
        self.settings = settings
        self.hw = hw
        self.db = db
        self.vision = vision or create_vision(settings)
        self.model = model or create_mixing_model(settings)
        self.optimizer = optimizer or create_optimizer(self.model, settings)
        self.calibrator = calibrator or create_sensor_calibrator(settings)
        self.card = card or load_reference_card(settings)

        self._lock = threading.RLock()
        self._changed = threading.Condition(self._lock)
        # Serialises pushes, so that listeners see revisions in order.
        self._notify_lock = threading.RLock()
        self._machine = StateMachine()
        self._actuators = GuardedActuators(hw, self._machine)
        self._jobs: queue.SimpleQueue[Callable[[], None] | None] = queue.SimpleQueue()
        self._pending = 0
        self._cancel = threading.Event()
        self._closing = threading.Event()
        self._worker: threading.Thread | None = None
        self._watchdog: threading.Thread | None = None
        self._unsubscribe_estop: Callable[[], None] | None = None
        self._listeners: list[StatusListener] = []
        self._started = False
        self._closed = False
        self._busy = False
        self._stop: _StopRequest | None = None
        self._training = False
        self._trained_at: datetime | None = None
        self._comparison: dict[str, Any] | None = None
        self._heartbeat_at = 0.0
        self._revision = 0
        self._shown: DisplayStatus | None = None
        self._display_failed = False

        self._pump_cal = PumpCalibration.nominal(settings)
        self._sensor_cal: SensorCalibration | None = None
        self._camera_cal: CameraCalibration | None = None
        self._cal_dates: dict[CalibrationKind, datetime | None] = dict.fromkeys(CalibrationKind)

        self._mode = Mode.NONE
        self._session: Session | None = None
        self._estop_pressed = False
        self._hw_faults: tuple[FaultInfo, ...] = ()
        # The same faults as the hardware reported them. A part listed here was
        # not initialised and stays unusable until the next acknowledge.
        self._uninitialised: tuple[Fault, ...] = ()
        # Actuators that cannot be relied on to be off. Cleared only by an
        # acknowledge after which both initialise and check are clean.
        self._unsafe: tuple[Component, ...] = ()
        self._ack_refusal: str | None = None
        self._cup_uncertain = False
        self._clear_run()

    # Life cycle -------------------------------------------------------------

    def startup(self) -> Status:
        """Take the device into use: state Leerlauf, actuators off (F06).

        Initialises the hardware, loads the active calibrations (F53) and
        starts the worker. Nothing moves until a command arrives.
        """
        with self._lock:
            if self._started:
                raise RuntimeError("the controller was started already")
            self._started = True
        faults = self.hw.initialise()
        self._unsubscribe_estop = self.hw.estop.subscribe(self._on_estop)
        self._load_calibrations()
        self._close_interrupted_runs()
        with self._lock:
            self._hw_faults = tuple(fault_info(f) for f in faults)
            self._uninitialised = tuple(faults)
            self._heartbeat_at = self.hw.clock.now()
        for fault in faults:
            self._log_event(EventKind.FAULT, texts.fault_text(fault), details={"fault": str(fault)})

        self._worker = threading.Thread(target=self._work, name="klex-control", daemon=True)
        self._worker.start()
        if self.settings.control.heartbeat_timeout_s > 0:
            self._watchdog = threading.Thread(target=self._watch, name="klex-watch", daemon=True)
            self._watchdog.start()
        self._publish()

        for fault in faults:
            if fault.component in ACTUATORS:
                # An actuator that did not take up service is not Leerlauf: Abbruch.
                # Whether it may still be running is the fault's kind (STUCK).
                self._trip_fault(fault)
        try:
            if self.hw.estop.is_pressed():
                self._on_estop(True)
        except HardwareFault as exc:
            # An input that cannot be read must not pass as "not pressed".
            self._trip_fault(exc.fault)
        return self.status()

    def shutdown(self) -> None:
        """Stop everything and release the hardware. The database stays open."""
        with self._lock:
            if not self._started or self._closed:
                return
            self._closed = True
            busy = self._busy
        if busy:
            info = FaultInfo("internal", "internal", "Steuerung wird beendet", "shutdown")
            self._trip(_StopRequest(EndReason.FAULT, info.message, info))
        self._closing.set()
        self.hw.safe_stop()
        self._jobs.put(None)
        if self._worker is not None:
            self._worker.join(timeout=10.0)
        if self._watchdog is not None:
            self._watchdog.join(timeout=2.0)
        if self._unsubscribe_estop is not None:
            self._unsubscribe_estop()
        self.hw.close()

    def __enter__(self):
        self.startup()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.shutdown()

    # Observing ----------------------------------------------------------------

    def status(self) -> Status:
        with self._lock:
            return self._snapshot()

    def subscribe(self, listener: StatusListener) -> Callable[[], None]:
        """Call ``listener(status)`` on every change (Q06).

        The listener runs on the thread that caused the change, often the
        worker. It must return quickly and must not block.
        """
        with self._lock:
            self._listeners.append(listener)

        def unsubscribe() -> None:
            with self._lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)

        return unsubscribe

    def wait_until(self, predicate: Callable[[Status], bool], timeout: float = 10.0) -> Status:
        """Block until ``predicate(status)`` holds. Raises ``TimeoutError``."""
        with self._changed:
            if not self._changed.wait_for(lambda: predicate(self._snapshot()), timeout):
                raise TimeoutError(f"condition not met, state {self._machine.state.value}")
            return self._snapshot()

    def wait_idle(self, timeout: float = 10.0) -> Status:
        """Block until no flow runs and no stop is being carried out."""
        with self._changed:
            if not self._changed.wait_for(self._is_settled, timeout):
                raise TimeoutError(f"still busy in state {self._machine.state.value}")
            return self._snapshot()

    def _is_settled(self) -> bool:
        return not self._busy and self._stop is None and self._pending == 0

    def heartbeat(self) -> None:
        """Sign of life from the dashboard (F63). Every command counts as one."""
        now = self.hw.clock.now()
        with self._lock:
            self._heartbeat_at = now

    # Commands every mode shares --------------------------------------------

    def abort(self) -> None:
        """Stop what is going on (F05).

        While a flow runs: actuators off at once, state Abbruch, to be
        acknowledged. While the device only waits for the user (Auswahl,
        Rezept, between two self-test targets): straight back to Leerlauf,
        because nothing has to be made safe. Both are logged.
        """
        with self._command(Command.ABORT):
            busy = self._busy
            if not busy:
                run_id = self._run_id
                self._end_session()
        if busy:
            text = texts.END_REASON_TEXT[EndReason.USER_ABORT]
            self._trip(_StopRequest(EndReason.USER_ABORT, text))
        else:
            self._log_event(EventKind.ABORT, texts.CANCELLED_BEFORE_START, run_id=run_id)

    def acknowledge(self) -> None:
        """Leave Abbruch after the user has looked at the device (F62).

        Refused while the emergency stop is still pressed. Only this command
        arms the actuators again; nothing restarts on its own.
        """
        with self._command(Command.ACKNOWLEDGE):
            try:
                pressed = self.hw.estop.is_pressed()
            except HardwareFault:
                pressed = False  # initialise() reports the unreadable input below
            if pressed:
                raise CommandError("Der Not-Aus ist noch gedrückt.")
            self._ack_refusal = None
            self._launch(self._job_acknowledge)
        if threading.current_thread() is self._worker:
            return  # called from a status listener: the result comes with the status
        # Whether the actuators can be taken into use again only shows when the
        # worker has tried. This command waits for that, so that a refusal
        # reaches the caller as one, with its reason.
        try:
            self.wait_idle(timeout=30.0)
        except TimeoutError:
            return
        with self._lock:
            refusal = self._ack_refusal
        if refusal is not None:
            raise CommandError(refusal)

    def end_session(self) -> None:
        """Leave data capture or a calibration without saving anything more."""
        with self._command(Command.END_SESSION):
            self._end_session()

    def _job_acknowledge(self) -> None:
        faults = self.hw.initialise()
        with self._lock:
            still_pressed = self._estop_pressed
        if still_pressed:
            # Pressed again between the command and now: stay in Abbruch.
            self.hw.safe_stop()
            return
        found = (*faults, *self.hw.check())
        stuck = self._actuators_stuck(found)
        blocked = [f for f in found if f.component in ACTUATORS]
        if stuck or blocked:
            # An actuator that may still run, or that did not take up service:
            # disarm again and stay in Abbruch. Leerlauf would look idle.
            self.hw.safe_stop()
            self._note_unsafe(stuck)
            refusal = (
                texts.acknowledge_refused(stuck) if stuck else texts.acknowledge_blocked(blocked[0])
            )
            with self._lock:
                self._hw_faults = tuple(fault_info(f) for f in faults)
                self._uninitialised = tuple(faults)
                self._ack_refusal = self._message = refusal
            return
        with self._lock:
            self._cancel.clear()
            self._end_session()
            self._unsafe = ()
            self._hw_faults = tuple(fault_info(f) for f in faults)
            self._uninitialised = tuple(faults)
        self._log_event(EventKind.ACKNOWLEDGE, texts.ACKNOWLEDGED)
        for fault in faults:
            self._log_event(EventKind.FAULT, texts.fault_text(fault), details={"fault": str(fault)})

    # Command plumbing -------------------------------------------------------

    def _allowed(self) -> frozenset[Command]:
        """Commands that are possible right now. Called with the lock held."""
        raise NotImplementedError

    def _session_infos(
        self,
    ) -> tuple[DataCaptureInfo | None, SelftestInfo | None, CalibrationInfo | None]:
        return (None, None, None)

    @contextmanager
    def _command(self, command: Command) -> Iterator[None]:
        with self._lock:
            if not self._started or self._closed:
                raise CommandError("Die Steuerung läuft nicht.")
            if command not in self._allowed():
                raise CommandError(texts.command_refused(command.value, self._machine.state.value))
            self._heartbeat_at = self.hw.clock.now()
            self._message = None
            yield
        self._publish()

    def _launch(self, flow: Callable[[], None]) -> None:
        """Hand a flow to the worker. Called with the lock held."""
        self._busy = True
        self._enqueue(lambda: self._run_flow(flow))

    def _enqueue(self, item: Callable[[], None]) -> None:
        with self._lock:
            self._pending += 1
        self._jobs.put(item)

    def _run_flow(self, flow: Callable[[], None]) -> None:
        try:
            if self._machine.state is not State.ABORT:
                self._checkpoint()
            flow()
        finally:
            self._everything_off()
            with self._lock:
                self._busy = False

    def _work(self) -> None:
        while True:
            item = self._jobs.get()
            if item is None:
                return
            try:
                self._run_item(item)
            except Exception as exc:
                # Whatever went wrong in the fault handling itself: the device
                # must not stay in a state that moves things.
                log.exception("stop handling failed")
                self._last_resort(exc)
            finally:
                with self._changed:
                    self._pending -= 1
                    self._changed.notify_all()

    def _run_item(self, item: Callable[[], None]) -> None:
        try:
            item()
        except _Stop:
            pass
        except HardwareFault as exc:
            self._trip_fault(exc.fault)
        except Exception as exc:
            log.exception("flow failed")
            self._trip_internal(exc)
        with self._lock:
            stopping = self._stop is not None
        if stopping:
            self._finalise_stop()
        self._publish()

    def _trip_internal(self, exc: BaseException) -> None:
        info = FaultInfo("internal", "internal", texts.INTERNAL_FAULT, repr(exc))
        self._trip(_StopRequest(EndReason.FAULT, texts.INTERNAL_FAULT, info))

    def _last_resort(self, exc: BaseException) -> None:
        """Safe stop and Abbruch with nothing but steps that cannot fail. Never raises."""
        with suppress(Exception):
            self.hw.safe_stop()
        with suppress(Exception):
            self._note_unsafe(self._actuators_stuck(self.hw.check()))
        info = FaultInfo("internal", "internal", texts.INTERNAL_FAULT, repr(exc))
        with self._lock:
            run_id = self._run_id if self._run_open else None
            request = self._stop
            self._stop = None
            self._cancel.set()
            self._run_open = False
            self._round_open = False
            self._prompt = None
            if request is None or request.fault is None:
                self._end_reason = EndReason.FAULT if request is None else request.reason
                self._reason_text = texts.INTERNAL_FAULT if request is None else request.text
                self._fault = info if request is None else request.fault
            else:
                self._end_reason, self._reason_text, self._fault = (
                    request.reason,
                    request.text,
                    request.fault,
                )
            # Abbruch is reachable from every state, so this cannot fail.
            self._machine.to(State.ABORT)
            reason = self._end_reason
        if run_id is not None:
            with suppress(Exception):
                self.db.finish_run(run_id, reason, at=self.hw.clock.wall())
        self._log_event(
            _EVENT_KIND.get(reason, EventKind.FAULT),
            texts.INTERNAL_FAULT,
            run_id=run_id,
            details={"error": repr(exc)},
        )
        with suppress(Exception):
            self._publish()

    # Safe stop (F05, F61, F63) ------------------------------------------------

    def _trip(self, request: _StopRequest) -> None:
        """Request a stop. Any thread, returns quickly, actuators are off after."""
        with self._changed:
            current = self._stop
            # The emergency stop outranks whatever else is being handled.
            if current is None or (
                request.reason is EndReason.EMERGENCY_STOP
                and current.reason is not EndReason.EMERGENCY_STOP
            ):
                self._stop = request
            self._cancel.set()
            self._changed.notify_all()
        self.hw.safe_stop()
        self._enqueue(lambda: None)

    def _trip_fault(self, fault: Fault) -> None:
        # The stop first: nothing below may keep the actuators running.
        try:
            info = fault_info(fault)
        except Exception:
            info = FaultInfo("internal", "internal", texts.INTERNAL_FAULT, repr(fault))
        try:
            self._trip(_StopRequest(EndReason.FAULT, info.message, info))
        finally:
            self._note_unsafe(self._actuators_stuck((fault,)))

    @staticmethod
    def _actuators_stuck(faults: Sequence[Fault]) -> tuple[Component, ...]:
        """Actuators that may still be running: exactly the faults of kind STUCK."""
        return tuple(
            c
            for c in ACTUATORS
            if any(f.component is c and f.kind is FaultKind.STUCK for f in faults)
        )

    def _note_unsafe(self, components: Sequence[Component]) -> None:
        """Remember actuators whose output may still be on, and say so once.

        A pump among them makes the book of the cup worthless: what runs out
        after a stop that failed is not known (F31).
        """
        with self._lock:
            new = tuple(c for c in components if c not in self._unsafe)
            if not new:
                return
            self._unsafe = tuple(c for c in ACTUATORS if c in (*self._unsafe, *new))
            if Component.PUMPS in new:
                self._cup_uncertain = True
            alarm = texts.actuator_alarm(self._unsafe)
            uncertain = self._cup_uncertain
            run_id = self._run_id
        message = f"{alarm} {texts.CUP_UNCERTAIN}." if uncertain else alarm
        self._log_event(
            EventKind.FAULT,
            message,
            run_id=run_id,
            details={"unsafe_actuators": [c.value for c in new], "cup_uncertain": uncertain},
        )

    def _on_estop(self, pressed: bool) -> None:
        with self._lock:
            self._estop_pressed = pressed
        if pressed:
            text = texts.END_REASON_TEXT[EndReason.EMERGENCY_STOP]
            self._trip(_StopRequest(EndReason.EMERGENCY_STOP, text))
        else:
            # Releasing changes nothing but the message: the device stays in
            # Abbruch and disarmed until the user acknowledges (F62).
            self._enqueue(lambda: self._log_event(EventKind.INFO, texts.ESTOP_RELEASED))

    def _heartbeat_lost(self) -> bool:
        timeout = self.settings.control.heartbeat_timeout_s
        if timeout <= 0:
            return False
        with self._lock:
            # Retraining moves nothing, so a silent dashboard is no danger then.
            watching = (
                self._busy
                and not self._training
                and self._stop is None
                and self._machine.state is not State.ABORT
            )
            last = self._heartbeat_at
        return watching and self.hw.clock.now() - last > timeout

    def _trip_connection(self) -> None:
        timeout = self.settings.control.heartbeat_timeout_s
        info = FaultInfo(
            "dashboard", "connection", texts.CONNECTION_LOST, f"no heartbeat for {timeout} s"
        )
        self._trip(_StopRequest(EndReason.FAULT, f"Störung: {texts.CONNECTION_LOST}", info))

    def _watch(self) -> None:
        # Real time on purpose: this thread must be able to interrupt a pump
        # run, and a virtual clock only moves while the worker waits on it.
        interval = self.settings.control.watchdog_interval_s
        while not self._closing.wait(interval):
            try:
                if self._heartbeat_lost():
                    self._trip_connection()
            except Exception:
                # A watchdog that dies stops watching for good: keep going.
                log.exception("watchdog check failed")

    def _finalise_stop(self) -> None:
        """Book, log and show a stop. Worker thread only."""
        at = self.hw.clock.wall()
        # safe_stop never raises, also when it could not switch off. Whether
        # it could is only visible by asking the actuators afterwards.
        self._note_unsafe(self._actuators_stuck(self.hw.check()))
        with self._lock:
            request = self._stop
            if request is None:
                return
            self._stop = None
            details = self._frozen()
            run_id = self._run_id if self._run_open else None
            number = self._round
            round_open = self._round_open
            interrupted = RoundInfo(
                number=number or 0,
                dosed_ml=self._round_dosed,
                cup_ml=self._cup,
                measured=self._round_measured,
                delta_e=self._round_delta,
                outcome=request.reason,
                duration_s=self.hw.clock.now() - self._round_started,
            )
            last_delta = self._last_delta_e
        if request.fault is not None:
            details["fault"] = plain(request.fault)

        if run_id is not None:
            try:
                if round_open and number:
                    self.db.add_round(
                        run_id,
                        number,
                        interrupted.dosed_ml,
                        interrupted.cup_ml,
                        interrupted.measured,
                        interrupted.delta_e,
                        outcome=request.reason,
                        at=at,
                    )
                self.db.finish_run(run_id, request.reason, last_delta, at=at)
            except Exception:
                log.exception("could not store the stopped run")
        self._log_event(_EVENT_KIND[request.reason], request.text, run_id=run_id, details=details)

        with self._lock:
            if run_id is not None and round_open and number:
                self._history = (*self._history, interrupted)
            self._stopped(request.reason)
            self._run_open = False
            self._round_open = False
            self._end_reason = request.reason
            self._reason_text = request.text
            self._fault = request.fault
            self._prompt = None
            self._machine.to(State.ABORT)

    def _stopped(self, reason: EndReason) -> None:
        """Hook for flows that keep their own results. Lock held."""

    def _frozen(self) -> dict[str, Any]:
        """The run as it stood when it was stopped (F61). Lock held."""
        return plain(
            {
                "state": self._machine.state,
                "mode": self._mode,
                "round": self._round,
                "target": self._target,
                "recipe_ml": None if self._recipe is None else self._recipe.volumes_ml,
                "dosed_ml": self._round_dosed,
                "cup_ml": self._cup,
                "last_measurement": self._last_measurement,
                "last_delta_e": self._last_delta_e,
                "unsafe_actuators": [c.value for c in self._unsafe],
                "cup_uncertain": self._cup_uncertain,
            }
        )

    # Status -------------------------------------------------------------------

    def _clear_run(self) -> None:
        self._target: Lab | None = None
        self._target_source = ""
        self._candidates: tuple[DominantColour, ...] = ()
        self._recipe: Recipe | None = None
        self._cup: Volumes = EMPTY
        self._last_measurement: Lab | None = None
        self._last_channels: tuple[float, ...] | None = None
        self._last_delta_e: float | None = None
        self._history: tuple[RoundInfo, ...] = ()
        self._run_id: int | None = None
        self._run_open = False
        self._round: int | None = None
        self._round_open = False
        self._round_dosed: Volumes = EMPTY
        self._round_measured: Lab | None = None
        self._round_delta: float | None = None
        self._round_started = 0.0
        self._end_reason: EndReason | None = None
        self._reason_text: str | None = None
        self._fault: FaultInfo | None = None
        self._prompt: Prompt | None = None
        self._message: str | None = None
        self._cup_uncertain = False

    def _end_session(self) -> None:
        """Back to Leerlauf with nothing selected. Lock held."""
        self._clear_run()
        self._mode = Mode.NONE
        self._session = None
        self._machine.to(State.IDLE)

    def _snapshot(self) -> Status:
        data_capture, selftest, calibration = self._session_infos()
        return Status(
            revision=self._revision,
            state=self._machine.state,
            mode=self._mode,
            busy=self._busy,
            stopping=self._stop is not None,
            allowed_commands=tuple(sorted(self._allowed())) if self._started else (),
            prompt=self._prompt,
            message=self._message,
            round=self._round,
            max_rounds=None if self._round is None else self.settings.mixing.max_rounds,
            target=self._target,
            target_source=self._target_source,
            candidates=self._candidates,
            recipe=self._recipe,
            cup_ml=self._cup,
            last_measurement=self._last_measurement,
            last_channels=self._last_channels,
            last_delta_e=self._last_delta_e,
            history=self._history,
            run_id=self._run_id,
            end_reason=self._end_reason,
            # In Abbruch the instruction to the user outranks the cause.
            reason_text=self._alarm_text() or self._reason_text,
            fault=self._fault,
            estop_pressed=self._estop_pressed,
            unsafe_actuators=tuple(c.value for c in self._unsafe),
            alarm_text=self._alarm_text(),
            cup_uncertain=self._cup_uncertain,
            hardware_faults=self._hw_faults,
            calibrated=CalibrationDates(
                pump=self._cal_dates[CalibrationKind.PUMP],
                camera=self._cal_dates[CalibrationKind.CAMERA],
                sensor=self._cal_dates[CalibrationKind.SENSOR],
            ),
            data_capture=data_capture,
            selftest=selftest,
            calibration=calibration,
            # A list of single patches has no grid: only the patch flow fits it.
            camera_calibration_default=(
                "patches" if self.card.is_list else self.settings.control.camera_calibration_default
            ),
            model=ModelInfo(
                name=str(getattr(self.model, "name", "")),
                fitted=bool(getattr(self.model, "fitted", True)),
                training=self._training,
                trained_at=self._trained_at,
                comparison=self._comparison,
            ),
        )

    def _alarm_text(self) -> str | None:
        if not self._unsafe:
            return None
        alarm = texts.actuator_alarm(self._unsafe)
        return f"{alarm} {texts.CUP_UNCERTAIN}." if self._cup_uncertain else alarm

    def _publish(self) -> None:
        """Push the current status to display and listeners."""
        with self._notify_lock:
            with self._changed:
                self._revision += 1
                status = self._snapshot()
                listeners = tuple(self._listeners)
                self._changed.notify_all()
            self._show(status)
            for listener in listeners:
                try:
                    listener(status)
                except Exception:
                    log.exception("status listener failed")

    def _show(self, status: Status) -> None:
        """Mirror the status on the display (F04). A dead display stops nothing."""
        shown = DisplayStatus(
            state=status.state.value,
            round=status.round,
            max_rounds=status.max_rounds,
            delta_e=status.last_delta_e,
            # What the user must do right now comes before why the run ended.
            reason=status.alarm_text or status.reason_text,
        )
        if shown == self._shown:
            return
        try:
            self.hw.display.show(shown)
        except HardwareError as exc:
            if not self._display_failed:
                self._display_failed = True
                self._log_event(
                    EventKind.FAULT, "Störung Statusdisplay", details={"fault": str(exc)}
                )
            return
        self._shown = shown
        self._display_failed = False

    def _set_state(self, state: State) -> None:
        self._machine.to(state)
        self._publish()

    def _log_event(
        self,
        kind: EventKind,
        message: str,
        run_id: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        try:
            self.db.log_event(kind, message, run_id, details, at=self.hw.clock.wall())
        except Exception:
            log.exception("could not write the event log")

    # Calibrations (F53) -------------------------------------------------------

    def _load_calibrations(self) -> None:
        loaders: dict[CalibrationKind, Callable[[dict], Any]] = {
            CalibrationKind.PUMP: PumpCalibration.from_dict,
            CalibrationKind.SENSOR: SensorCalibration.from_dict,
            CalibrationKind.CAMERA: CameraCalibration.from_dict,
        }
        for kind, load in loaders.items():
            record = self.db.latest_calibration(kind)
            if record is None:
                continue
            try:
                value = load(record.data)
                self._probe_calibration(kind, value)
            except (KeyError, TypeError, ValueError) as exc:
                # Made by an earlier method or damaged: the user repairs this
                # through the calibration flow, it is no reason to refuse to start.
                self._log_event(
                    EventKind.INFO,
                    f"Gespeicherte Kalibrierung ({texts.CALIBRATION_TEXT[kind.value]}) "
                    "ist ungültig, bitte neu kalibrieren",
                    details={"error": str(exc)},
                )
                continue
            self._activate(kind, value, record.created_at)

    def _probe_calibration(self, kind: CalibrationKind, value: Any) -> None:
        """Raise ``ValueError`` if the current implementation cannot use it."""
        if kind is CalibrationKind.CAMERA:
            self.vision.to_lab(np.zeros((1, 3), dtype=np.uint8), value)
        elif kind is CalibrationKind.SENSOR:
            self.calibrator.to_lab(SensorReading.from_array(np.ones(N_SENSOR_VALUES)), value)

    def _activate(self, kind: CalibrationKind, value: Any, at: datetime) -> None:
        with self._lock:
            if kind is CalibrationKind.PUMP:
                self._pump_cal = value
            elif kind is CalibrationKind.SENSOR:
                self._sensor_cal = value
            else:
                self._camera_cal = value
            self._cal_dates[kind] = at

    def _close_interrupted_runs(self) -> None:
        """A run without an end is one a power cut or restart interrupted."""
        at = self.hw.clock.wall()
        for run in self.db.list_runs(limit=50):
            if run.end_reason is None:
                self.db.finish_run(run.id, EndReason.FAULT, at=at)
                self._log_event(EventKind.FAULT, texts.RESTART_INTERRUPTED, run_id=run.id)

    # Steps shared by all flows ------------------------------------------------

    def _checkpoint(self) -> None:
        """Leave the flow if a stop was requested or the dashboard is gone."""
        with self._lock:
            stopping = self._stop is not None
        if stopping:
            raise _Stop
        if self._heartbeat_lost():
            self._trip_connection()
            raise _Stop

    def _sleep(self, seconds: float) -> None:
        """Wait on the device clock, in slices, so that a stop is noticed."""
        slice_s = max(self.settings.control.poll_interval_s, 0.01)
        remaining = seconds
        while remaining > 1e-9:
            part = min(remaining, slice_s)
            if not self.hw.clock.sleep(part, self._cancel):
                self._checkpoint()
                raise _Stop
            remaining -= part
            self._checkpoint()

    def _precheck(self, *components: Component) -> None:
        """Refuse to start a flow whose parts do not answer (F63).

        That includes a part that was missing when the hardware was last
        initialised: even if it answers again by now, its driver was never
        taken into use, so it surfaces as that part's fault and the user
        acknowledges to initialise it.
        """
        with self._lock:
            uninitialised = self._uninitialised
        for fault in (*self.hw.check(), *uninitialised):
            if fault.component in components:
                raise HardwareFault(fault)

    def _capture_frame(self) -> np.ndarray:
        self._precheck(Component.CAMERA)
        try:
            return self.hw.camera.capture()
        except SafetyViolation as exc:
            raise HardwareFault(Fault(Component.CAMERA, FaultKind.MISSING, str(exc))) from None

    def _everything_off(self) -> None:
        with suppress(Exception):
            self.hw.stirrer.off()
        with suppress(Exception):
            if self.hw.sensor.led_is_on():
                self.hw.sensor.set_led(False)

    def _room_ml(self) -> float:
        with self._lock:
            return self.settings.mixing.max_volume_ml - total_ml(self._cup)

    def _fit_to_cup(self, additions: Sequence[float]) -> Volumes:
        """Scale an addition down so that the cup stays within F32."""
        volumes = as_volumes(additions)
        total = total_ml(volumes)
        room = max(0.0, self._room_ml())
        if total <= room or total <= 0:
            return volumes
        return as_volumes([v * room / total for v in volumes])

    def _dose(self, additions: Sequence[float]) -> None:
        """Dose one channel after the other (F30) and keep the cup book (F31)."""
        dosing = self.settings.dosing
        self._set_state(State.DOSE)
        first = True
        for channel, wanted in enumerate(self._fit_to_cup(additions)):
            if wanted <= 0:
                continue
            if not first:
                self._sleep(dosing.pause_between_pumps_s)
            first = False
            remaining = wanted
            # More than one run only if the amount needs longer than the
            # longest run the pump bank accepts.
            while remaining > 1e-6:
                self._checkpoint()
                seconds = min(self._pump_cal.seconds_for(channel, remaining), dosing.max_run_s)
                if seconds <= 0:
                    break
                remaining -= self._pump(channel, seconds)

    def _pump(self, channel: int, seconds: float) -> float:
        """One pump run. Returns the amount it delivered by the calibration."""
        started = self.hw.clock.now()
        try:
            run = self._actuators.run_pump(channel, seconds)
        except HardwareFault:
            # The pump may have run for a while before the driver failed.
            self._book(channel, min(seconds, max(0.0, self.hw.clock.now() - started)))
            raise
        except SafetyViolation:
            # Disarmed by a stop this flow has not seen yet: nothing ran.
            self._checkpoint()
            raise
        delivered = self._book(channel, run.actual_s)
        if not run.completed:
            self._interrupted()
        return delivered

    def _book(self, channel: int, seconds: float) -> float:
        """Add what a run of ``seconds`` delivered to the cup book (F31, F61)."""
        delivered = self._pump_cal.volume_for(channel, seconds)
        if delivered <= 0:
            return 0.0
        with self._lock:
            cup = list(self._cup)
            dosed = list(self._round_dosed)
            cup[channel] += delivered
            dosed[channel] += delivered
            self._cup = as_volumes(cup)
            self._round_dosed = as_volumes(dosed)
        self._publish()
        return delivered

    def _interrupted(self) -> None:
        """A pump run ended early. Find out why and leave the flow."""
        self._checkpoint()
        # Stopped below us before our own listener ran: ask the input itself.
        try:
            pressed = self.hw.estop.is_pressed()
        except HardwareFault as exc:
            self._trip_fault(exc.fault)
            raise _Stop from None
        if pressed:
            self._on_estop(True)
        else:
            info = FaultInfo(Component.PUMPS.value, "io", texts.PUMP_STOPPED, "run not completed")
            self._trip(_StopRequest(EndReason.FAULT, f"Störung: {texts.PUMP_STOPPED}", info))
        raise _Stop

    def _stir(self, stir_s: float | None = None) -> None:
        """Stir, switch off, let the liquid come to rest (F33)."""
        stirring = self.settings.stirring
        self._set_state(State.STIR)
        try:
            self._actuators.stirrer_on()
            self._sleep(stirring.stir_time_s if stir_s is None else stir_s)
        finally:
            self._actuators.stirrer_off()
        self._sleep(stirring.settle_time_s)

    def _measure(self, led: bool = True) -> SensorReading:
        """One measurement value: the mean of several readings (F40)."""
        self._set_state(State.MEASURE)
        self._checkpoint()
        self._precheck(Component.SENSOR)
        readings = []
        try:
            self.hw.sensor.set_led(led)
            for _ in range(self.settings.sensor.readings_per_measurement):
                readings.append(self.hw.sensor.read())
                self._checkpoint()
        except SafetyViolation as exc:
            # A sensor that is not in use is a sensor fault, not a bug of ours.
            raise HardwareFault(Fault(Component.SENSOR, FaultKind.MISSING, str(exc))) from None
        finally:
            with suppress(HardwareError):
                self.hw.sensor.set_led(False)
        return average_readings(readings)

    def _channels(self, reading: SensorReading) -> tuple[float, ...]:
        """The measurement as ten normalised sensor values, as data points store it."""
        return tuple(float(v) for v in self.calibrator.normalise(reading, self._sensor_cal))

    def _dose_stir_measure(self, additions: Sequence[float]) -> tuple[SensorReading, Lab]:
        """The core of every round: add, mix, look at the result."""
        if self._sensor_cal is None:
            raise RuntimeError("no sensor calibration")
        self._dose(additions)
        self._stir()
        reading = self._measure()
        return reading, self.calibrator.to_lab(reading, self._sensor_cal)
