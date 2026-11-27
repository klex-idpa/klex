"""Mischbetrieb (F50): target, recipe, first mix and the correction loop."""

from __future__ import annotations

from collections.abc import Sequence

from klex.api.db import EventKind, RunMode
from klex.color.lab import Lab
from klex.color.mix import EMPTY, total_ml
from klex.color.model import DataPoint
from klex.color.optimizer import Recipe
from klex.control import texts
from klex.control.core import ACTUATOR_PARTS, CommandError, Core
from klex.control.state import EndReason, State
from klex.control.status import Command, Mode, RoundInfo


class MixingMixin(Core):
    # Commands -----------------------------------------------------------------

    def capture(self) -> None:
        """Photograph the object and find its dominant colours (F12)."""
        with self._command(Command.CAPTURE):
            self._launch(self._job_capture)

    def select_colour(self, index: int) -> None:
        """Take one of the captured colours as the target (F12)."""
        with self._command(Command.SELECT_COLOUR):
            if not isinstance(index, int) or not 0 <= index < len(self._candidates):
                raise CommandError("Diese Farbe steht nicht zur Auswahl.")
            target = self._candidates[index].lab
            self._launch(lambda: self._job_recipe(target, "camera"))

    def set_target(self, target: Lab, source: str = "lab") -> None:
        """Enter the target directly (F13). ``source`` goes into the log,

        for example ``hex``, ``rgb`` or ``lab``.
        """
        if not isinstance(target, Lab):
            raise CommandError("Die Zielfarbe ist ungültig.")
        with self._command(Command.SET_TARGET):
            self._launch(lambda: self._job_recipe(target, source))

    def start_mix(self) -> None:
        """Start mixing the shown recipe into a fresh, empty cup (F50)."""
        with self._command(Command.START_MIX):
            recipe = self._recipe
            source = self._target_source
            assert recipe is not None
            self._launch(lambda: self._job_mix(recipe, source))

    def reset(self) -> None:
        """Leave Fertig once the cup is taken out. Back to Leerlauf."""
        with self._command(Command.RESET):
            self._end_session()

    # Flows --------------------------------------------------------------------

    def _job_capture(self) -> None:
        with self._lock:
            self._clear_run()
            self._mode = Mode.MIX
            calibration = self._camera_cal
        self._set_state(State.CAPTURE)
        frame = self.hw.camera.capture()
        self._checkpoint()
        colours = self.vision.dominant_colours(frame, calibration)
        with self._lock:
            if colours:
                self._candidates = tuple(colours)
                self._machine.to(State.SELECT)
            else:
                # An empty box is the user's to fix, not a fault.
                self._end_session()
                self._message = "Kein Gegenstand erkannt: Die Fotobox scheint leer zu sein."

    def _job_recipe(self, target: Lab, source: str) -> None:
        with self._lock:
            candidates = self._candidates
            self._clear_run()
            self._candidates = candidates
            self._mode = Mode.MIX
            self._target = target
            self._target_source = source
        self._set_state(State.RECIPE)
        recipe = self.optimizer.first_recipe(target)
        with self._lock:
            self._recipe = recipe
        if recipe.reachable:
            return
        # F22: refused before the start. It still goes into the log (T08).
        limit = self.settings.mixing.unreachable_delta_e
        message = (
            f"{texts.END_REASON_TEXT[EndReason.UNREACHABLE]}: erwartete Abweichung "
            f"Delta E {recipe.expected_delta_e:.1f}, Schwelle {limit:.1f}"
        )
        at = self.hw.clock.wall()
        run_id = self.db.start_run(RunMode.MIX, target, source, at=at)
        self.db.set_run_recipe(run_id, recipe.volumes_ml, recipe.expected_delta_e)
        self.db.finish_run(run_id, EndReason.UNREACHABLE, at=at)
        self._log_event(EventKind.INFO, message, run_id=run_id)
        with self._lock:
            self._message = message

    def _job_mix(self, recipe: Recipe, source: str) -> None:
        self._run_mix(recipe, RunMode.MIX, source, None)

    def _run_mix(self, recipe: Recipe, mode: RunMode, source: str, series: str | None) -> EndReason:
        """First mix and corrections until a limit of F44 or the target is met.

        Expects state Rezept and an empty cup. Ends in Fertig.
        """
        mixing = self.settings.mixing
        target = recipe.target
        self._precheck(*ACTUATOR_PARTS)
        clock = self.hw.clock
        run_id = self.db.start_run(mode, target, source, series, at=clock.wall())
        self.db.set_run_recipe(run_id, recipe.volumes_ml, recipe.expected_delta_e)
        started = clock.now()
        with self._lock:
            self._run_id = run_id
            self._run_open = True

        additions = recipe.volumes_ml
        number = 0
        while True:
            number += 1
            round_started = clock.now()
            with self._lock:
                self._round = number
                self._round_open = True
                self._round_dosed = EMPTY
                self._round_measured = None
                self._round_delta = None
                self._round_started = round_started
            reading, measured = self._dose_stir_measure(additions)
            round_s = clock.now() - round_started
            delta_e = measured.delta_e(target)  # F42
            with self._lock:
                self._round_measured = self._last_measurement = measured
                self._round_delta = self._last_delta_e = delta_e
            self._set_state(State.EVALUATE)

            elapsed = clock.now() - started
            outcome: EndReason | None = None
            if delta_e <= mixing.delta_e_limit:
                outcome = EndReason.REACHED
            elif number >= mixing.max_rounds:
                outcome = EndReason.MAX_ROUNDS
            elif self._room_ml() < mixing.min_dose_ml:
                outcome = EndReason.MAX_VOLUME
            elif elapsed >= mixing.max_total_time_s:
                outcome = EndReason.MAX_TIME
            else:
                self._set_state(State.CORRECT)
                with self._lock:
                    cup = self._cup
                correction = self.optimizer.correction(target, cup, measured)  # F43
                additions = self._fit_to_cup(correction.additions_ml)
                if not correction.improves or total_ml(additions) <= 0:
                    outcome = EndReason.NO_IMPROVEMENT
                elif elapsed + self._round_estimate_s(additions) > mixing.max_total_time_s:
                    # A round that cannot finish in time is not started: the
                    # loop ends at the limit, not after it (F44).
                    outcome = EndReason.MAX_TIME

            self._checkpoint()
            at = clock.wall()
            with self._lock:
                info = RoundInfo(
                    number=number,
                    dosed_ml=self._round_dosed,
                    cup_ml=self._cup,
                    measured=measured,
                    delta_e=delta_e,
                    outcome=outcome,
                    duration_s=round_s,
                )
            self.db.add_round(
                run_id, number, info.dosed_ml, info.cup_ml, measured, delta_e, outcome, at=at
            )
            # Every measured round also feeds the model (risk table, chapter 7.3).
            # Series and source tell these points apart from capture-mode ones.
            channels = tuple(float(v) for v in self.calibrator.normalise(reading, self._sensor_cal))
            self.db.add_data_point(
                DataPoint(info.cup_ml, measured, channels),
                f"run-{run_id}",
                at=at,
                source=mode.value,
            )
            with self._lock:
                self._round_open = False
                self._history = (*self._history, info)
            if outcome is not None:
                break
            self._publish()

        self.db.finish_run(run_id, outcome, delta_e, at=clock.wall())
        with self._lock:
            self._run_open = False
            self._end_reason = outcome
            self._reason_text = texts.END_REASON_TEXT[outcome]
            self._machine.to(State.DONE)
        return outcome

    def _round_estimate_s(self, additions: Sequence[float]) -> float:
        """How long a correction round with these additions takes."""
        dosing = self.settings.dosing
        stirring = self.settings.stirring
        runs = [self._pump_cal.seconds_for(ch, ml) for ch, ml in enumerate(additions) if ml > 0]
        pauses = max(0, len(runs) - 1) * dosing.pause_between_pumps_s
        measuring = self.settings.control.measure_time_estimate_s
        return sum(runs) + pauses + stirring.stir_time_s + stirring.settle_time_s + measuring
