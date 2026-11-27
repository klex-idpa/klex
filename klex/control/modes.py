"""Data capture (F51) and self-test (F52)."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from klex.api.db import EventKind, RunMode
from klex.color.mix import EMPTY, Volumes, as_volumes, total_ml
from klex.color.model import DataPoint, create_mixing_model
from klex.color.optimizer import create_optimizer
from klex.color.training import collection_plan, refit_model
from klex.config import N_CHANNELS
from klex.control import texts
from klex.control.core import ACTUATOR_PARTS, CommandError
from klex.control.mixing import MixingMixin
from klex.control.sessions import DataCaptureSession, SelftestSession
from klex.control.state import EndReason, State
from klex.control.status import Command, Mode, Prompt, SelftestResult


class ModesMixin(MixingMixin):
    # Data capture -------------------------------------------------------------

    def start_data_capture(
        self, series: str | None = None, seed: int | None = None, random: bool = False
    ) -> None:
        """Open data capture with a fresh, empty cup (F51).

        ``series`` names the session in the database; every cup gets its own
        series derived from it. Additions without amounts follow the collection
        plan of the model training (cups filled to different levels, steps of
        water only), or are random with ``random=True``. ``seed`` chooses the
        plan or makes the random recipes repeatable.
        """
        with self._command(Command.START_DATA_CAPTURE):
            self._clear_run()
            base = series or f"dc-{self.hw.clock.wall():%Y%m%d-%H%M%S}"
            plan_seed = seed or 0
            self._session = DataCaptureSession(
                base=base,
                rng=np.random.default_rng(seed),
                plan=None if random else collection_plan(self.settings, seed=plan_seed),
                plan_seed=plan_seed,
            )
            self._mode = Mode.DATA_CAPTURE

    def add_data_point(self, additions_ml: Sequence[float] | None = None) -> None:
        """Add to the cup, stir, measure and store the result as a data point.

        ``additions_ml``: five amounts in ml. Without it a random addition is
        dosed. The stored point holds the whole cup content, so points of one
        cup build on each other (F51).
        """
        with self._command(Command.ADD_DATA_POINT):
            session = self._data_capture()
            room = self._room_ml()
            planned = False
            if additions_ml is None and session.plan is not None:
                additions = self._planned_addition(session)
                source, planned = "plan", True
            elif additions_ml is None:
                additions = self._random_addition(session, room)
                source = "random"
            else:
                try:
                    additions = as_volumes(additions_ml)
                except (TypeError, ValueError):
                    raise CommandError("Die Zugabe braucht fünf Mengen, keine negativ.") from None
                if total_ml(additions) <= 0:
                    raise CommandError("Die Zugabe ist leer.")
                if total_ml(additions) > room + 1e-9:
                    raise CommandError(
                        f"Die Zugabe passt nicht mehr in den Becher (noch {room:.1f} ml frei)."
                    )
                source = "manual"
            self._launch(lambda: self._job_data_point(session, additions, source, planned))

    def measure_cup(self, extra_stir_s: float = 0.0) -> None:
        """Measure what is in the cup again, without adding anything (T05, T09).

        With ``extra_stir_s`` above 0 the cup is stirred that long and left to
        settle first. The result is in ``status.last_measurement`` and
        ``status.last_channels``. Nothing is stored: the cup content has not
        changed, so it would only be a duplicate data point.
        """
        try:
            stir_s = float(extra_stir_s)
        except (TypeError, ValueError):
            raise CommandError("Die Rührzeit ist keine Zahl.") from None
        if not 0.0 <= stir_s <= self.settings.mixing.max_total_time_s:
            raise CommandError("Die Rührzeit ist ungültig.")
        with self._command(Command.MEASURE_CUP):
            self._launch(lambda: self._job_measure_cup(stir_s))

    def _job_measure_cup(self, stir_s: float) -> None:
        self._precheck(*ACTUATOR_PARTS)
        if stir_s > 0:
            # F03 has no way from Leerlauf to Rühren, and none is added for
            # this: the flow passes through Dosieren with nothing to dose.
            self._set_state(State.DOSE)
            self._stir(stir_s)
        reading = self._measure()
        measured = self.calibrator.to_lab(reading, self._sensor_cal)
        channels = self._channels(reading)
        with self._lock:
            self._last_measurement = measured
            self._last_channels = channels
            self._machine.to(State.IDLE)

    def confirm_cup_change(self) -> None:
        """The user has put a fresh, empty cup in place (F51, F52)."""
        with self._command(Command.CONFIRM_CUP_CHANGE):
            session = self._session
            if isinstance(session, SelftestSession):
                self._launch(lambda: self._job_selftest_target(session))
                return
            session = self._data_capture()
            self._clear_run()
            session.cup_number += 1
            session.points_in_cup = 0
            session.step = 0

    def _data_capture(self) -> DataCaptureSession:
        session = self._session
        assert isinstance(session, DataCaptureSession)
        return session

    def _cup_plan(self, session: DataCaptureSession) -> list[Volumes]:
        """Planned additions for the current cup, empty ones left out."""
        assert session.plan is not None
        cups = len(session.plan)
        again, index = divmod(session.cup_number - 1, cups)
        if again:
            # More cups than one plan holds: carry on with the next plan.
            plan = collection_plan(self.settings, cups=cups, seed=session.plan_seed + again)
        else:
            plan = session.plan
        return [step for step in plan[index] if total_ml(step) > 0]

    def _plan_steps_left(self, session: DataCaptureSession) -> int | None:
        if session.plan is None:
            return None
        return max(0, len(self._cup_plan(session)) - session.step)

    def _planned_addition(self, session: DataCaptureSession) -> Volumes:
        steps = self._cup_plan(session)
        if session.step >= len(steps):
            raise CommandError("Dieser Becher ist fertig. Bitte den Becher wechseln.")
        return steps[session.step]

    def _random_addition(self, session: DataCaptureSession, room: float) -> Volumes:
        control = self.settings.control
        first = total_ml(self._cup) <= 0
        total = control.data_capture_first_ml if first else control.data_capture_addition_ml
        total = min(total, room)
        shares = session.rng.dirichlet(np.full(N_CHANNELS, 0.5))
        volumes = shares * total
        # Amounts the pumps cannot dose reproducibly go to the largest share.
        volumes[volumes < self.settings.mixing.min_dose_ml] = 0.0
        if volumes.sum() <= 0:
            volumes[int(np.argmax(shares))] = total
        return as_volumes(volumes * total / volumes.sum())

    def _job_data_point(
        self, session: DataCaptureSession, additions: Volumes, source: str, planned: bool
    ) -> None:
        self._precheck(*ACTUATOR_PARTS)
        with self._lock:
            self._round_dosed = EMPTY
        reading, measured = self._dose_stir_measure(additions)
        with self._lock:
            cup = self._cup
        channels = self._channels(reading)
        self.db.add_data_point(
            DataPoint(cup, measured, channels),
            session.series,
            at=self.hw.clock.wall(),
            source=source,
        )
        with self._lock:
            session.points_in_cup += 1
            session.points_total += 1
            self._last_measurement = measured
            self._last_channels = channels
            self._machine.to(State.IDLE)
            if planned:
                session.step += 1
            if session.plan is not None:
                full = self._plan_steps_left(session) == 0
            else:
                # The next random addition has to fit, otherwise the cup is full.
                full = self._room_ml() < self.settings.control.data_capture_addition_ml
            if full or self._room_ml() < self.settings.mixing.min_dose_ml:
                self._prompt = Prompt.CUP_CHANGE

    # Model (F20, F24) ---------------------------------------------------------

    def retrain_model(self) -> None:
        """Build the mixing model again from all stored data points.

        Only in Leerlauf, never during a run. Rounds of mixing runs are data
        points themselves, so the fit reads data points only. Afterwards the
        new model and a new optimizer are in use. The result is in
        ``status.model`` and ``status.message``.
        """
        with self._command(Command.RETRAIN_MODEL):
            self._training = True
            self._launch(self._job_retrain)

    def _job_retrain(self) -> None:
        message = None
        try:
            # Counted here, so that the user gets the numbers in German instead
            # of the wording of the training code.
            needed = self.settings.model.min_data_points
            present = len(self.db.list_data_points())
            if present < needed:
                message = texts.too_few_points(needed, present)
                return
            try:
                comparison, _ = refit_model(self.db, self.settings, include_runs=False)
            except ValueError as exc:
                # The user's to fix with more data, not a fault.
                message = texts.MODEL_NOT_FITTED
                self._log_event(EventKind.INFO, message, details={"error": str(exc)})
                return
            model = create_mixing_model(self.settings)
            optimizer = create_optimizer(model, self.settings)
            test = comparison.variant(comparison.chosen).test
            message = texts.model_fitted(comparison.chosen, test.mean_delta_e)
            with self._lock:
                self.model, self.optimizer = model, optimizer
                self._comparison = comparison.to_dict()
                self._trained_at = self.hw.clock.wall()
            self._log_event(EventKind.INFO, message, details={"n_points": comparison.n_points})
        finally:
            with self._lock:
                self._training = False
                self._message = message

    # Self-test ----------------------------------------------------------------

    def start_selftest(self, targets: int | None = None) -> None:
        """Choose reachable card patches as targets and wait for the first cup."""
        count = self.settings.selftest.targets_per_run if targets is None else targets
        if not isinstance(count, int) or count < 1:
            raise CommandError("Der Selbsttest braucht mindestens eine Zielfarbe.")
        with self._command(Command.START_SELFTEST):
            self._launch(lambda: self._job_selftest_prepare(count))

    def _job_selftest_prepare(self, count: int) -> None:
        reachable = []
        for patch in self.card.patches:
            recipe = self.optimizer.first_recipe(patch.lab)
            self._checkpoint()
            if recipe.reachable:
                reachable.append((patch, recipe))
        if not reachable:
            with self._lock:
                self._message = "Kein Feld der Referenzkarte liegt im erreichbaren Farbraum."
            return
        # The patches the model is most sure about: the same ones every time,
        # so that self-tests stay comparable.
        reachable.sort(key=lambda item: item[1].expected_delta_e)
        with self._lock:
            self._clear_run()
            self._session = SelftestSession(
                series=f"st-{self.hw.clock.wall():%Y%m%d-%H%M%S}", targets=reachable[:count]
            )
            self._mode = Mode.SELFTEST
            self._prompt = Prompt.CUP_CHANGE

    def _job_selftest_target(self, session: SelftestSession) -> None:
        patch, recipe = session.targets[session.index]
        source = f"card:{patch.name}"
        with self._lock:
            self._machine.to(State.IDLE)
            self._clear_run()
            self._target = recipe.target
            self._target_source = source
            self._recipe = recipe
        self._set_state(State.RECIPE)
        reason = self._run_mix(recipe, RunMode.SELFTEST, source, session.series)
        with self._lock:
            self._selftest_result(session, reason)
            if session.index < len(session.targets):
                self._prompt = Prompt.CUP_CHANGE

    def _selftest_result(self, session: SelftestSession, reason: EndReason) -> None:
        patch, recipe = session.targets[session.index]
        session.results.append(
            SelftestResult(
                patch=patch.name,
                target=recipe.target,
                run_id=self._run_id,
                end_reason=reason,
                final_delta_e=self._last_delta_e,
                rounds=len(self._history),
                delta_e_per_round=tuple(r.delta_e for r in self._history),
            )
        )
        session.index += 1

    def _stopped(self, reason: EndReason) -> None:
        session = self._session
        if isinstance(session, SelftestSession) and self._run_open:
            self._selftest_result(session, reason)
        super()._stopped(reason)
