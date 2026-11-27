"""The tests of chapter 8 that have a software part.

Every function carries out one test on the bench and fills in its protocol
entry: measured values as tables, then the pass criteria with the limit taken
from the settings. The functions only use commands of the Controller and
what the modules already offer (repeatability, training).
"""

from __future__ import annotations

import csv
import io
import time
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass

import numpy as np

from klex.api.db import EventKind, RunMode
from klex.api.export import data_points_csv, runs_csv
from klex.color.lab import Lab, delta_e_2000_many
from klex.color.mix import total_ml
from klex.color.training import refit_model
from klex.config import N_CHANNELS
from klex.control import CommandError, EndReason, Mode, State, Status
from klex.control.status import SelftestInfo
from klex.control.texts import END_REASON_TEXT
from klex.hal import Component, FaultKind
from klex.hal.sim import CardScene, ObjectScene
from klex.protokoll.bench import Bench, NotRunnable
from klex.protokoll.entry import Entry
from klex.protokoll.web import Browser, Dashboard
from klex.vision.repeatability import (
    PatchRepeatability,
    RepeatabilityReport,
    default_patches,
    measure_repeatability,
)

LIMIT_REASONS = (
    EndReason.MAX_ROUNDS,
    EndReason.MAX_VOLUME,
    EndReason.MAX_TIME,
    EndReason.NO_IMPROVEMENT,
)

# Factor on real time for a simulated device in the tests with a dashboard.
# Slow enough that a first mix outlasts the heartbeat window of F63.
_SIM_SPEED_DASHBOARD = 5.0
# Address of the device in its own WLAN (deploy/wlan-ap.sh).
_DEVICE_ADDRESS = "10.42.0.1"

# Simulated seconds into a step at which the simulated person acts.
_SIM_DELAY_S = {State.DOSE: 2.0, State.STIR: 4.0}


@dataclass(frozen=True)
class Check:
    id: str
    title: str
    requirements: str
    run: Callable[[Bench, Entry], None]
    steps: tuple[str, ...] = ()


# What the simulated person does and sees -------------------------------------


def _empty_cup(hw) -> None:
    hw.world.empty_cup()


def _stays_still(hw) -> bool:
    """Nothing flows or turns, also not over the next half minute."""
    world = hw.world
    before = world.cup_volumes()
    hw.clock.advance(30.0)
    return (
        world.pump_flowing() is None
        and not world.stirrer_turning()
        and world.cup_volumes() == before
    )


def _stands(hw) -> bool:
    return hw.world.pump_flowing() is None and not hw.world.stirrer_turning()


def _only_channel(channel: int) -> Callable[[object], bool]:
    def truth(hw) -> bool:
        volumes = hw.world.cup_volumes()
        others = sum(v for i, v in enumerate(volumes) if i != channel)
        return volumes[channel] > 0 and others == 0 and hw.world.pump_flowing() is None

    return truth


def _display_shows(state: State, reason: str | None) -> Callable[[object], bool]:
    def truth(hw) -> bool:
        shown = hw.display.current
        return shown is not None and shown.state == state.value and shown.reason == reason

    return truth


# Small helpers -----------------------------------------------------------------


def _lab(lab: Lab | None) -> str:
    return "-" if lab is None else f"{lab.L:.1f} / {lab.a:.1f} / {lab.b:.1f}"


def _spread(labs: Sequence[Lab]) -> float:
    """Largest Delta E 2000 between any two of the colours."""
    values = np.array([lab.as_tuple() for lab in labs])
    return float(delta_e_2000_many(values[:, None, :], values[None, :, :]).max())


def _pump_name(bench: Bench, channel: int) -> str:
    return f"Pumpe {channel + 1} ({bench.settings.channels.labels[channel]})"


def _wanted(bench: Bench, step: str) -> bool:
    return bench.steps is None or step in bench.steps


def _measure_again(bench: Bench, extra_stir_s: float = 0.0) -> Lab:
    """Measure the cup as it is, after optional extra stirring, without dosing."""
    bench.controller.measure_cup(extra_stir_s)
    measured = bench.done().last_measurement
    assert measured is not None
    return measured


def _prepare_mix(bench: Bench, target: Lab, source: str) -> Status:
    """Enter a target and wait for its recipe. Raises if it cannot be started."""
    bench.controller.set_target(target, source)
    status = bench.done()
    if not status.allows("start_mix"):
        raise NotRunnable(f"Die Zielfarbe lässt sich nicht starten: {status.message}")
    return status


def _round_rows(status: Status) -> list[dict[str, object]]:
    return [
        {
            "Durchgang": info.number,
            "Zugabe ml": round(total_ml(info.dosed_ml), 2),
            "Becher ml": round(total_ml(info.cup_ml), 2),
            "Gemessen L / a / b": _lab(info.measured),
            "Delta E": None if info.delta_e is None else round(info.delta_e, 2),
            "Dauer s": round(info.duration_s, 1),
            "Ende": "" if info.outcome is None else END_REASON_TEXT[info.outcome],
        }
        for info in status.history
    ]


def _run_selftest(bench: Bench, count: int) -> SelftestInfo:
    """A complete self-test (F52). The person only changes cups."""
    c = bench.controller
    c.start_selftest(count)
    status = bench.done()
    if status.mode is not Mode.SELFTEST or status.selftest is None:
        raise NotRunnable(status.message or "Der Selbsttest liess sich nicht starten.")
    while not status.selftest.finished:
        info = status.selftest
        name = info.patches[info.next_index]
        bench.person.do(
            f"Leeren Becher einsetzen (Zielfarbe {info.next_index + 1} von "
            f"{len(info.patches)}: {name}).",
            act=_empty_cup,
        )
        c.confirm_cup_change()
        status = bench.done()
    info = status.selftest
    c.reset()
    return info


def _selftest_rows(info: SelftestInfo) -> list[dict[str, object]]:
    return [
        {
            "Feld": result.patch,
            "Ziel L / a / b": _lab(result.target),
            "Durchgänge": result.rounds,
            "Delta E pro Durchgang": ", ".join(
                "-" if d is None else f"{d:.2f}" for d in result.delta_e_per_round
            ),
            "Delta E am Ende": result.final_delta_e,
            "Ergebnis": END_REASON_TEXT[result.end_reason],
            "Vorgang": result.run_id,
        }
        for result in info.results
    ]


# T02 -----------------------------------------------------------------------------


def t02(bench: Bench, e: Entry) -> None:
    p = bench.settings.protokoll
    c = bench.controller
    bench.require()
    rows = []
    for channel in range(N_CHANNELS):
        name = _pump_name(bench, channel)
        bench.person.do(
            f"Messbecher unter den Dosierkopf stellen. Danach läuft {name} "
            f"{p.pump_check_run_s:.0f} s lang.",
            act=_empty_cup,
        )
        c.start_pump_calibration(channel)
        c.run_pump_calibration(p.pump_check_run_s)
        status = bench.done()
        ran_s = status.calibration.pending_run_s if status.calibration else None
        only = bench.person.see(
            f"Lief nur {name}, und steht sie jetzt wieder?", truth=_only_channel(channel)
        )
        rows.append(
            {
                "Pumpe": name,
                "Laufzeit Soll s": p.pump_check_run_s,
                "Laufzeit Ist s": ran_s,
                "Nur diese Pumpe lief": only,
                "Steht nach dem Lauf": bench.nothing_runs(),
            }
        )
        c.end_session()
    e.table("Jede Pumpe einzeln", rows)
    e.check(
        "Nur die gewählte Pumpe läuft, bei jeder der fünf Pumpen",
        all(r["Nur diese Pumpe lief"] and r["Steht nach dem Lauf"] for r in rows),
    )

    # Stop by command: a long run is ended with the abort command.
    channel = N_CHANNELS - 1
    name = _pump_name(bench, channel)
    bench.person.do(
        f"Messbecher leeren und wieder hinstellen. {name} startet für "
        f"{p.pump_stop_run_s:.0f} s und wird nach {p.pump_stop_after_s:.0f} s per Befehl gestoppt.",
        act=_empty_cup,
    )
    c.start_pump_calibration(channel)

    def stop() -> None:
        with suppress(CommandError):
            c.abort()

    bench.on_state(State.DOSE, lambda: bench.after(p.pump_stop_after_s, stop))
    c.run_pump_calibration(p.pump_stop_run_s)
    status = bench.wait()
    flow = bench.settings.dosing.nominal_flow_ml_per_s
    stopped = bench.person.see(
        "Hat die Pumpe auf den Befehl sofort gestoppt?",
        truth=lambda hw: (
            hw.world.pump_flowing() is None
            and hw.world.cup_volumes()[channel] < 0.5 * flow * p.pump_stop_run_s
        ),
    )
    e.fact("Stopp auf Befehl", f"{name}, Zustand danach {status.state.value}")
    e.check(
        "Die Pumpe stoppt auf Befehl (Abbruch im Dashboard)",
        stopped
        and status.state is State.ABORT
        and status.end_reason is EndReason.USER_ABORT
        and bench.nothing_runs(),
    )
    c.acknowledge()
    bench.done()

    status = bench.restart()
    still = bench.person.see(
        "Die Steuerung wurde neu gestartet. Stehen alle Pumpen und der Rührer still "
        "(30 Sekunden beobachten)?",
        truth=_stays_still,
    )
    e.fact("Zustand nach dem Neustart", status.state.value)
    e.check(
        "Nach dem Neustart läuft keine Pumpe ohne Befehl",
        still and status.state is State.IDLE and not status.busy and bench.nothing_runs(),
    )
    e.note(
        "Der Neustart hier ist ein Neustart der Software. Das Aus- und Einschalten der "
        "Versorgung wird von Hand geprüft (docs/installation.md, Abschnitt 4) und hier ergänzt."
    )


# T03 -----------------------------------------------------------------------------


def t03(bench: Bench, e: Entry) -> None:
    dosing = bench.settings.dosing
    repeats = bench.settings.protokoll.dose_repeats
    c = bench.controller
    bench.require("pump")
    calibration = bench.pump_calibration()
    target, tolerance = dosing.test_dose_ml, dosing.tolerance
    single, summary = [], []
    for channel in range(N_CHANNELS):
        name = _pump_name(bench, channel)
        seconds = calibration.seconds_for(channel, target)
        c.start_pump_calibration(channel)
        amounts = []
        for number in range(1, repeats + 1):
            bench.person.do(
                f"Leeren Messzylinder unter den Dosierkopf stellen ({name}, "
                f"Ausgabe {number} von {repeats}).",
                act=_empty_cup,
            )
            c.run_pump_calibration(seconds)
            bench.done()
            amount = bench.person.read(
                f"Abgelesene Menge im Messzylinder in ml ({name}, nach dem Nachtropfen)",
                truth=lambda hw, channel=channel: hw.world.cup_volumes()[channel],
            )
            c.enter_pump_amount(amount)
            amounts.append(amount)
            single.append(
                {
                    "Pumpe": name,
                    "Ausgabe": number,
                    "Laufzeit s": round(seconds, 2),
                    "Soll ml": target,
                    "Ist ml": round(amount, 2),
                    "Abweichung %": round(100 * (amount - target) / target, 2),
                }
            )
        # The runs only serve the test: the stored calibration stays as it is.
        c.end_session()
        worst = max(abs(a - target) / target for a in amounts)
        summary.append(
            {
                "Pumpe": name,
                "Fördermenge ml/s": round(calibration.flow_ml_per_s[channel], 4),
                "Nachlauf ml": round(calibration.afterflow_ml[channel], 3),
                "Mittel ml": round(float(np.mean(amounts)), 2),
                "Streuung ml": round(max(amounts) - min(amounts), 2),
                "Grösste Abweichung %": round(100 * worst, 2),
            }
        )
        e.check(
            f"{name}: jede der {repeats} Ausgaben innerhalb der Toleranz um {target:g} ml",
            worst <= tolerance,
            limit=f"±{100 * tolerance:g} %",
            setting="dosing.tolerance",
        )
    e.table("Einzelne Ausgaben", single)
    e.table("Je Kanal (Fördermenge und Nachlauf aus der gültigen Kalibrierung)", summary)
    e.note(
        "Nachlauf reproduzierbar: Die Streuung der Ausgaben je Kanal (Spalte «Streuung ml») "
        "enthält den Nachlauf jedes Laufs. Bei nicht erfüllter Toleranz F34 auslösen "
        "(Wägezelle prüfen)."
    )


# T04 -----------------------------------------------------------------------------


def _lay_patch(lab: Lab) -> Callable[[object], None]:
    """The simulated person lays one strip of the fan at the patch place."""
    return lambda hw: setattr(hw.world, "scene", ObjectScene(((lab, 1.0),), coverage=0.3))


def _repeat_single_patches(bench: Bench, calibration) -> RepeatabilityReport:
    """T04 with a reference without a grid: one patch at a time at the patch place."""
    c = bench.controller
    camera = bench.settings.camera
    card = c.card
    results = []
    chosen = default_patches(card, camera.repeat_patches)
    for number, index in enumerate(chosen, start=1):
        patch = card.patches[index]
        bench.person.do(
            f"Farbfeld «{patch.name}» in der Fotobox an den Messort legen (wie bei der "
            f"Kalibrierung) und die Tür schliessen (Feld {number} von {len(chosen)}).",
            act=_lay_patch(patch.lab),
        )
        # The camera is no actuator: it is read directly while the Controller idles.
        labs = [
            c.vision.patch_colour(bench.hw.camera.capture(), calibration)
            for _ in range(camera.repeat_captures)
        ]
        values = np.array([lab.as_tuple() for lab in labs])
        mean = Lab.from_array(values.mean(axis=0))
        results.append(
            PatchRepeatability(
                index=index,
                name=patch.name,
                nominal=patch.lab,
                captures=tuple(labs),
                mean=mean,
                spread_delta_e=_spread(labs),
                deviation_delta_e=mean.delta_e(patch.lab),
            )
        )
    return RepeatabilityReport(tuple(results), camera.repeat_captures, camera.repeat_delta_e)


def t04(bench: Bench, e: Entry) -> None:
    c = bench.controller
    bench.require("camera")
    calibration = bench.camera_calibration()
    if bench.camera_calibrated_from_patches():
        way = "einzelne Farbfelder am Messort (Farbfächer)"
        report = _repeat_single_patches(bench, calibration)
        bench.person.do(
            "Farbfeld wieder entnehmen.",
            act=lambda hw: setattr(hw.world, "scene", ObjectScene()),
        )
    else:
        way = "Referenzkarte mit Raster, ein Bild für alle Felder"
        bench.person.do(
            "Referenzfarbkarte in die Fotobox legen (gleiche Lage wie bei der Kalibrierung) "
            "und die Tür schliessen.",
            act=lambda hw: setattr(hw.world, "scene", CardScene(c.card)),
        )
        # The camera is no actuator: it is read directly while the Controller idles.
        report = measure_repeatability(
            bench.hw.camera.capture, c.vision, calibration, c.card, bench.settings
        )
        bench.person.do(
            "Referenzfarbkarte wieder entnehmen.",
            act=lambda hw: setattr(hw.world, "scene", ObjectScene()),
        )
    e.table("Felder der Referenz", report.rows())
    e.fact("Referenz", f"{c.card.name}, {way}")
    e.fact("Sollwerte angegeben für", c.card.stated_for)
    e.fact("Aufnahmen pro Feld", report.captures)
    e.fact("Mittlere Abweichung vom Sollwert", f"Delta E {report.mean_deviation_delta_e:.2f}")
    e.fact("Restabweichung der Kamerakalibrierung", f"Delta E {calibration.residual_delta_e:.2f}")
    e.check(
        f"Grösste Streuung eines Felds: Delta E {report.max_spread_delta_e:.2f}",
        report.passed,
        limit=f"unter Delta E {report.limit_delta_e:g}",
        setting="camera.repeat_delta_e",
    )


# T05 -----------------------------------------------------------------------------


def t05(bench: Bench, e: Entry) -> None:
    p = bench.settings.protokoll
    limit = bench.settings.sensor.repeat_delta_e
    c = bench.controller
    bench.require("pump", "sensor")
    recipe = p.repeat_recipes[0]
    bench.person.do("Leeren Becher einsetzen.", act=_empty_cup)
    c.start_data_capture(series=f"T05-{bench.stamp()}", random=True)
    c.add_data_point(recipe)
    bench.done()

    rows = []
    for series, moved in (("ohne Becherwechsel", False), ("mit Becherwechsel", True)):
        labs = []
        for number in range(1, p.sensor_repeats + 1):
            if moved:
                bench.person.do(
                    f"Becher herausnehmen und wieder einsetzen (Messung {number} "
                    f"von {p.sensor_repeats})."
                )
            labs.append(_measure_again(bench))
            rows.append(
                {
                    "Reihe": series,
                    "Messung": number,
                    "L": round(labs[-1].L, 2),
                    "a": round(labs[-1].a, 2),
                    "b": round(labs[-1].b, 2),
                    "Delta E zur ersten": round(labs[-1].delta_e(labs[0]), 2),
                }
            )
        spread = _spread(labs)
        e.check(
            f"Streuung {series}: Delta E {spread:.2f} über {p.sensor_repeats} Messungen",
            spread < limit,
            limit=f"unter Delta E {limit:g}",
            setting="sensor.repeat_delta_e",
        )
    c.end_session()
    e.fact("Mischung (ml je Kanal)", ", ".join(f"{v:g}" for v in recipe))
    e.fact("Einzelmessungen pro Messwert", bench.settings.sensor.readings_per_measurement)
    e.table("Messungen derselben Mischung", rows)


# T06 -----------------------------------------------------------------------------


def t06(bench: Bench, e: Entry) -> None:
    bench.require()
    try:
        # Nothing is saved: the model in operation is not touched by the test.
        comparison, _ = refit_model(bench.db, bench.settings, include_runs=False, save=False)
    except ValueError as error:
        raise NotRunnable(f"Zu wenig Datenpunkte für das Mischmodell ({error}).") from None
    names = {"absorption": "Lineares Absorptionsmodell", "neural-net": "Neuronales Netz"}
    e.table(
        "Vorhersagefehler der beiden Varianten (Delta E 2000)",
        [
            {
                "Variante": names.get(v.name, v.name),
                "Training Mittel": round(v.train.mean_delta_e, 2),
                "Training Maximum": round(v.train.max_delta_e, 2),
                "Prüfung Mittel": round(v.test.mean_delta_e, 2),
                "Prüfung Maximum": round(v.test.max_delta_e, 2),
                "Hinweis": v.note,
            }
            for v in comparison.variants
        ],
    )
    e.fact("Datenpunkte", f"{comparison.n_points} (Training {comparison.n_train}, Prüfung "
           f"{comparison.n_test})")  # fmt: skip
    e.fact(
        "Aufteilung",
        "nach Bechern" if comparison.split == "series" else "nach einzelnen Datenpunkten",
    )
    e.fact("Anteil Training", bench.settings.model.train_fraction)
    e.fact("Gewählte Variante", names.get(comparison.chosen, comparison.chosen))
    best = min(comparison.variants, key=lambda v: v.test.mean_delta_e)
    e.check(
        "Beide Varianten sind trainiert und an zurückgehaltenen Datenpunkten geprüft",
        len(comparison.variants) == 2 and comparison.n_test > 0,
    )
    e.check(
        "Gewählt ist die Variante mit dem kleineren mittleren Delta E auf den Prüfdaten",
        comparison.chosen == best.name,
    )
    in_use = bench.controller.status().model
    e.fact("Modell im Betrieb", names.get(in_use.name, in_use.name))
    if in_use.name != comparison.chosen or not in_use.fitted:
        e.note(
            "Das Modell im Betrieb ist nicht die hier gewählte Variante: Modell neu erstellen "
            "(Dashboard, oder `.venv/bin/python -m klex.color.training --nur-datenpunkte`)."
        )


# T07 -----------------------------------------------------------------------------


def t07(bench: Bench, e: Entry) -> None:
    mixing = bench.settings.mixing
    wanted = bench.settings.protokoll.reference_colours
    bench.require("pump", "sensor", "model")
    info = _run_selftest(bench, wanted)
    e.table(
        "Referenzfarben (Felder der Referenzkarte im erreichbaren Farbraum)", _selftest_rows(info)
    )
    e.check(
        f"{wanted} Referenzfarben gemischt (gemischt: {len(info.results)})",
        len(info.results) == wanted,
    )
    reached = [r for r in info.results if r.end_reason is EndReason.REACHED]
    e.check(
        f"Grenzwert erreicht bei {len(reached)} von {len(info.results)} Farben",
        len(reached) == len(info.results),
        limit=f"Delta E {mixing.delta_e_limit:g}",
        setting="mixing.delta_e_limit",
    )
    most = max((r.rounds for r in info.results), default=0)
    e.check(
        f"Höchstens {mixing.max_rounds} Durchgänge (grösste Anzahl: {most})",
        most <= mixing.max_rounds,
        limit=f"{mixing.max_rounds} Durchgänge",
        setting="mixing.max_rounds",
    )
    if len(reached) != len(info.results):
        e.note("Nicht erreichte Farben sind von Hand zu begründen (F46 ist eine Soll-Anforderung).")


# T08 -----------------------------------------------------------------------------


def t08(bench: Bench, e: Entry) -> None:
    mixing = bench.settings.mixing
    p = bench.settings.protokoll
    c = bench.controller
    bench.require("pump", "sensor", "model")

    # Part 1: a colour out of reach is refused before anything moves.
    target = Lab(*p.unreachable_target)
    c.set_target(target, "lab")
    status = bench.done()
    recipe = status.recipe
    run = bench.db.list_runs(limit=1)[0]
    e.fact("Nicht erreichbare Zielfarbe L / a / b", _lab(target))
    e.fact("Erwartete Abweichung", f"Delta E {recipe.expected_delta_e:.1f}")
    e.fact("Meldung", status.message)
    e.check(
        "Nicht erreichbare Farbe wird vor dem Start abgelehnt (Start nicht möglich)",
        not recipe.reachable and not status.allows("start_mix"),
        limit=f"erwartete Abweichung über Delta E {mixing.unreachable_delta_e:g}",
        setting="mixing.unreachable_delta_e",
    )
    e.check(
        "Die Ablehnung ist protokolliert und keine Pumpe ist gelaufen",
        run.end_reason == EndReason.UNREACHABLE
        and status.cup_total_ml == 0
        and bench.nothing_runs(),
    )
    c.abort()

    # Part 2: with a Delta E limit nothing can meet, the loop has to end at
    # the first limit of F44.
    bench.restart({"mixing": {"delta_e_limit": p.limit_test_delta_e}})
    try:
        c = bench.controller
        patch, _ = bench.reachable_patch()
        bench.person.do("Leeren Becher einsetzen.", act=_empty_cup)
        _prepare_mix(bench, patch.lab, f"card:{patch.name}")
        c.start_mix()
        status = bench.done()
        run = bench.db.get_run(status.run_id)
        rounds = bench.db.list_rounds(run.id)
        elapsed = sum(info.duration_s for info in status.history)
        true_ml = bench.person.read(
            "Menge im Becher in ml (Messzylinder oder Skala am Becher)",
            truth=lambda hw: hw.world.total_volume(),
        )
        e.table(f"Vorgang mit Grenzwert Delta E {p.limit_test_delta_e:g} (Feld {patch.name})",
                _round_rows(status))  # fmt: skip
        e.fact("Ende des Vorgangs", status.reason_text)
        e.fact("Becherinhalt laut Steuerung", f"{status.cup_total_ml:.1f} ml")
        e.fact("Becherinhalt gemessen", f"{true_ml:.1f} ml")
        e.fact("Gesamtzeit", f"{elapsed:.0f} s")
        e.check(
            "Der Kreislauf endet an einer Grenze aus F44",
            status.state is State.DONE and status.end_reason in LIMIT_REASONS,
        )
        e.check(
            "Der Abbruchgrund ist protokolliert (Vorgang und letzter Durchgang)",
            run.end_reason == status.end_reason and rounds[-1].outcome == status.end_reason,
        )
        e.check(
            "Volumen im Becher höchstens das Maximum",
            status.cup_total_ml <= mixing.max_volume_ml + 1e-6
            and true_ml <= mixing.max_volume_ml * (1 + bench.settings.dosing.tolerance),
            limit=f"{mixing.max_volume_ml:g} ml",
            setting="mixing.max_volume_ml",
        )
        e.check(
            f"Höchstens {mixing.max_rounds} Durchgänge und die maximale Gesamtzeit",
            len(status.history) <= mixing.max_rounds and elapsed <= mixing.max_total_time_s,
            limit=f"{mixing.max_rounds} Durchgänge, {mixing.max_total_time_s:g} s",
            setting="mixing.max_rounds, mixing.max_total_time_s",
        )
        c.reset()
    finally:
        bench.restart()


# T09 -----------------------------------------------------------------------------


def t09(bench: Bench, e: Entry) -> None:
    stirring = bench.settings.stirring
    c = bench.controller
    bench.require("pump", "sensor")
    rows = []
    for number, recipe in enumerate(bench.settings.protokoll.repeat_recipes, start=1):
        bench.person.do(f"Leeren Becher einsetzen (Rezept {number}).", act=_empty_cup)
        if number == 1:
            c.start_data_capture(series=f"T09-{bench.stamp()}", random=True)
        else:
            c.confirm_cup_change()
        c.add_data_point(recipe)
        first = bench.done().last_measurement
        second = _measure_again(bench, stirring.extra_stir_time_s)
        difference = first.delta_e(second)
        rows.append(
            {
                "Rezept": number,
                "ml je Kanal": ", ".join(f"{v:g}" for v in recipe),
                "Erste Messung L / a / b": _lab(first),
                "Nach zusätzlichem Rühren": _lab(second),
                "Delta E": round(difference, 2),
            }
        )
        e.check(
            f"Rezept {number}: zweite Messung weicht um Delta E {difference:.2f} ab",
            difference < stirring.extra_stir_delta_e,
            limit=f"unter Delta E {stirring.extra_stir_delta_e:g}",
            setting="stirring.extra_stir_delta_e",
        )
    c.end_session()
    e.fact("Rührzeit und Beruhigungszeit", f"{stirring.stir_time_s:g} s und "
           f"{stirring.settle_time_s:g} s")  # fmt: skip
    e.fact("Zusätzliche Rührzeit", f"{stirring.extra_stir_time_s:g} s")
    e.table("Messung vor und nach zusätzlichem Rühren", rows)


# T11 -----------------------------------------------------------------------------


def t11(bench: Bench, e: Entry) -> None:
    c = bench.controller
    bench.require("pump", "sensor", "model")
    patch, _ = bench.reachable_patch()
    rows = []
    for phase in (State.DOSE, State.STIR):
        where = f"Not-Aus beim {phase.value}"
        bench.person.do(
            f"Leeren Becher einsetzen. Hand an den Not-Aus: Sobald «JETZT» erscheint "
            f"(Zustand {phase.value}), den Not-Aus drücken.",
            act=_empty_cup,
        )
        _prepare_mix(bench, patch.lab, f"card:{patch.name}")
        bench.on_state(
            phase,
            lambda phase=phase: bench.person.now(
                "Not-Aus drücken!",
                act=lambda hw: hw.world.press_estop(),
                delay_s=_SIM_DELAY_S[phase],
            ),
        )
        c.start_mix()
        status = bench.wait()
        if status.state is not State.ABORT:
            e.check(f"{where}: der Not-Aus wurde rechtzeitig gedrückt", False)
            bench.recover()
            continue

        events = bench.db.list_events(kind=EventKind.EMERGENCY_STOP, run_id=status.run_id)
        frozen = events[0].details if events else {}
        run = bench.db.get_run(status.run_id)
        stands = bench.person.see("Stehen alle Pumpen und der Rührer?", truth=_stands)
        shown = bench.person.see(
            f"Zeigt das Statusdisplay «Abbruch» und «{status.reason_text}»?",
            truth=_display_shows(State.ABORT, status.reason_text),
        )
        refused = False
        try:
            c.acknowledge()
        except CommandError:
            refused = True
        e.check(
            f"{where}: Aktoren stoppen sofort",
            stands and bench.nothing_runs() and bench.disarmed(),
        )
        e.check(
            f"{where}: Abbruch mit dem eingefrorenen Zustand wird angezeigt",
            shown
            and status.end_reason is EndReason.EMERGENCY_STOP
            and status.estop_pressed
            and frozen.get("state") == phase.value,
        )
        e.check(
            f"{where}: solange der Taster gedrückt ist, ist kein Befehl möglich",
            status.allowed_commands == () and refused,
        )
        e.check(
            f"{where}: das Ereignis ist protokolliert",
            bool(events) and run.end_reason == EndReason.EMERGENCY_STOP,
        )

        bench.person.now("Not-Aus entriegeln.", act=lambda hw: hw.world.release_estop())
        c.wait_until(lambda s: not s.estop_pressed, bench.patience_s)
        after = bench.wait()
        still = bench.person.see(
            "Bleibt nach dem Entriegeln alles stehen (30 Sekunden beobachten)?",
            truth=_stays_still,
        )
        e.check(
            f"{where}: kein Wiederanlauf nach dem Entriegeln, nur Quittieren ist möglich",
            still
            and after.state is State.ABORT
            and after.allowed_commands == ("acknowledge",)
            and bench.nothing_runs(),
        )
        c.acknowledge()
        back = bench.wait()
        e.check(
            f"{where}: nach dem Quittieren wieder im Leerlauf",
            back.state is State.IDLE
            and bool(bench.db.list_events(limit=5, kind=EventKind.ACKNOWLEDGE)),
        )
        rows.append(
            {
                "Not-Aus im Zustand": frozen.get("state"),
                "Durchgang": frozen.get("round"),
                "Becher bei Halt ml": round(status.cup_total_ml, 2),
                "Rezept ml": ", ".join(f"{v:.1f}" for v in frozen.get("recipe_ml") or ()),
                "Letzte Messung": _lab(status.last_measurement),
                "Vorgang": status.run_id,
            }
        )
    e.table("Eingefrorener Vorgang (aus dem Ereignisprotokoll)", rows)
    e.note(
        "Die Trennung der Versorgung durch den Taster selbst (F60) ist Hardware und wird "
        "bei T01 und in docs/installation.md Abschnitt 4 geprüft."
    )


# T12 -----------------------------------------------------------------------------


def _fault_checks(bench: Bench, e: Entry, where: str, status: Status, source: str) -> None:
    """What F63 asks for after a fault: stopped, shown, logged."""
    fault = status.fault
    stands = bench.person.see("Stehen alle Pumpen und der Rührer?", truth=_stands)
    shown = bench.person.see(
        f"Zeigt das Statusdisplay «Abbruch» und «{status.reason_text}»?",
        truth=_display_shows(State.ABORT, status.reason_text),
    )
    events = bench.db.list_events(limit=5, kind=EventKind.FAULT)
    e.fact(f"{where}: Anzeige", status.reason_text)
    e.check(f"{where}: Aktoren stoppen", stands and bench.nothing_runs() and bench.disarmed())
    e.check(
        f"{where}: die Störung wird mit der Komponente angezeigt",
        shown
        and status.state is State.ABORT
        and status.end_reason is EndReason.FAULT
        and fault is not None
        and fault.source == source,
    )
    e.check(
        f"{where}: die Störung ist protokolliert",
        bool(events) and events[0].message == status.reason_text,
    )


def _t12_sensor(bench: Bench, e: Entry) -> None:
    where = "Sensor ab"
    c = bench.controller
    bench.require("pump", "sensor", "model")
    patch, _ = bench.reachable_patch()
    bench.person.do(
        "Leeren Becher einsetzen. Hand an den Stecker des Farbsensors: Sobald «JETZT» "
        "erscheint (Zustand Rühren), den Sensor abstecken.",
        act=_empty_cup,
    )
    _prepare_mix(bench, patch.lab, f"card:{patch.name}")
    bench.on_state(
        State.STIR,
        lambda: bench.person.now(
            "Farbsensor abstecken!",
            act=lambda hw: hw.world.inject_fault(Component.SENSOR, FaultKind.MISSING),
            delay_s=1.0,
        ),
    )
    c.start_mix()
    status = bench.wait()
    _fault_checks(bench, e, where, status, Component.SENSOR.value)
    bench.person.do(
        "Farbsensor wieder anstecken.", act=lambda hw: hw.world.clear_fault(Component.SENSOR)
    )
    bench.recover()
    status = c.status()
    e.check(
        f"{where}: nach der Behebung und dem Quittieren wieder bedienbar",
        status.state is State.IDLE
        and status.allows("set_target")
        and all(f.source != Component.SENSOR.value for f in status.hardware_faults),
    )


def _t12_camera(bench: Bench, e: Entry) -> None:
    bench.require("camera")
    camera = Component.CAMERA

    if bench.simulated:
        # Failure while the device runs. On the real device the ribbon cable
        # must not be pulled under power, so only the simulator does this.
        where = "Kamera fällt im Betrieb aus (nur Simulator)"
        c = bench.controller
        bench.person.do(
            "Kamera abstecken.", act=lambda hw: hw.world.inject_fault(camera, FaultKind.MISSING)
        )
        c.capture()
        status = bench.wait()
        _fault_checks(bench, e, where, status, camera.value)
        bench.person.do("Kamera wieder anstecken.", act=lambda hw: hw.world.clear_fault(camera))
        bench.recover()
        status = c.status()
        e.check(
            f"{where}: nach der Behebung und dem Quittieren wieder bedienbar",
            status.state is State.IDLE
            and status.allows("capture")
            and all(f.source != camera.value for f in status.hardware_faults),
        )
        bench.restart(before_start=lambda hw: hw.world.inject_fault(camera, FaultKind.MISSING))

    where = "Kamera fehlt beim Start"
    c = bench.controller
    status = c.status()
    missing = any(f.source == camera.value for f in status.hardware_faults)
    if not missing:
        e.check(f"{where}: Schritt durchgeführt", False)
        e.note(
            "Schritt Kamera: Das Flachbandkabel darf nur spannungsfrei gezogen werden. Gerät "
            "ausschalten, Kamera abstecken, einschalten und `.venv/bin/python -m klex.protokoll "
            "T12 --schritt kamera` starten."
        )
        return
    e.check(f"{where}: die Störung wird beim Start gemeldet", missing)
    try:
        c.capture()
        status = bench.wait()
        _fault_checks(bench, e, where, status, camera.value)
        bench.recover()
        status = c.status()
        e.check(
            f"{where}: nach dem Quittieren bleibt das Gerät ohne Kamera bedienbar "
            "(Zielfarbe eingeben)",
            status.state is State.IDLE and status.allows("set_target"),
        )
    finally:
        if bench.simulated:
            bench.restart()
            bench.hw.world.scene = ObjectScene()
    e.note(
        "Kamera am Gerät: nach dem Test ausschalten, Kamera anstecken, einschalten. Das "
        "Dashboard darf danach keine Störung der Kamera mehr melden; von Hand ergänzen."
    )


def _serve(bench: Bench) -> tuple[Dashboard, str]:
    """Start the web server of the product on the bench. Returns it and its address."""
    if bench.simulated:
        dashboard = Dashboard(bench.controller, "127.0.0.1", 0).start()
        return dashboard, dashboard.local_url
    api = bench.settings.api
    dashboard = Dashboard(bench.controller, api.host, api.port).start()
    return dashboard, f"http://{_DEVICE_ADDRESS}:{dashboard.port}"


def _t12_dashboard(bench: Bench, e: Entry) -> None:
    where = "Dashboard getrennt"
    bench.require("pump", "sensor", "model")
    patch, _ = bench.reachable_patch()
    bench.restart(watched=True, sim_speed=_SIM_SPEED_DASHBOARD)
    dashboard, url = _serve(bench)
    laptop = Browser(dashboard, bench.settings.api.heartbeat_interval_s)
    try:
        c = bench.controller
        bench.person.do(
            f"Laptop mit dem WLAN «kleX» verbinden, im Browser {url} öffnen und offen lassen. "
            "Leeren Becher einsetzen. Sobald «JETZT» erscheint (Zustand Dosieren), das WLAN "
            "am Laptop ausschalten.",
            act=lambda hw: (hw.world.empty_cup(), laptop.open()),
        )
        _prepare_mix(bench, patch.lab, f"card:{patch.name}")
        bench.on_state(
            State.DOSE,
            lambda: bench.person.now(
                "WLAN am Laptop ausschalten!", act=lambda hw: laptop.close(), delay_s=2.0
            ),
        )
        c.start_mix()
        status = bench.wait()
        _fault_checks(bench, e, where, status, "dashboard")
        e.fact(f"{where}: längste Pause ohne Lebenszeichen", f"{bench.heartbeat_timeout_s:g} s")
        bench.person.do(
            "WLAN am Laptop wieder einschalten und das Dashboard neu laden.",
            act=lambda hw: laptop.open(),
        )
        bench.recover()
        status = c.status()
        e.check(
            f"{where}: nach dem Verbinden und dem Quittieren wieder bedienbar",
            status.state is State.IDLE and status.allows("set_target"),
        )
    finally:
        laptop.close()
        dashboard.stop()
        bench.restart()


def _t12_output(bench: Bench, e: Entry) -> None:
    """A stirrer output that cannot be switched off any more (F60, F63).

    The driver reports this as its own fault kind, ``STUCK``. Only that kind
    asks for the emergency stop; an ordinary stirrer fault does not.
    """
    where = "Rührer lässt sich nicht abschalten (nur Simulator)"
    if not bench.simulated:
        # A real output cannot be made to stick without tampering with the wiring.
        e.note(
            f"{where}: am Gerät nicht nachstellbar, ohne in die Verkabelung einzugreifen. "
            "Geprüft im Simulator; die Anweisung zum Not-Aus steht in docs/bedienung.md."
        )
        return
    c = bench.controller
    bench.require("pump", "sensor", "model")
    patch, _ = bench.reachable_patch()
    stirrer = Component.STIRRER
    bench.person.do("Leeren Becher einsetzen.", act=_empty_cup)
    _prepare_mix(bench, patch.lab, f"card:{patch.name}")
    bench.on_state(
        State.STIR,
        lambda: bench.person.now(
            "Das Relais des Rührers klemmt.",
            act=lambda hw: hw.world.jam_output(stirrer),
            delay_s=1.0,
        ),
    )
    c.start_mix()
    status = bench.wait()
    alarm = status.alarm_text
    e.fact(f"{where}: Anzeige", alarm)
    alarmed = e.check(
        f"{where}: Abbruch mit der Aufforderung, den Not-Aus zu drücken",
        status.state is State.ABORT
        and status.unsafe_actuators == (stirrer.value,)
        and status.fault is not None
        and status.fault.kind == FaultKind.STUCK.value
        and alarm is not None
        and "Not-Aus drücken" in alarm
        and status.reason_text == alarm,
    )
    if not alarmed:
        bench.person.do("Relais wieder frei machen.", act=lambda hw: hw.world.free_output(stirrer))
        return
    shown = bench.person.see(
        f"Zeigt das Statusdisplay «Abbruch» und «{alarm}»?",
        truth=_display_shows(State.ABORT, alarm),
    )
    e.check(f"{where}: das Statusdisplay zeigt dieselbe Aufforderung", shown)
    refused = None
    try:
        c.acknowledge()
    except CommandError as error:
        refused = str(error)
    bench.wait()
    e.check(
        f"{where}: Quittieren wird abgelehnt, solange der Ausgang klemmt",
        refused is not None
        and refused.startswith("Quittieren ist noch nicht möglich. Der Rührer")
        and c.status().state is State.ABORT,
    )
    bench.person.now("Not-Aus drücken!", act=lambda hw: hw.world.press_estop())
    c.wait_until(lambda s: s.estop_pressed, bench.patience_s)
    bench.wait()
    stops = bench.person.see(
        "Steht der Rührer, solange der Not-Aus gedrückt ist?",
        truth=lambda hw: not hw.world.stirrer_turning(),
    )
    e.check(f"{where}: der Not-Aus hält den Rührer an", stops)
    bench.person.do(
        "Ursache beheben (Relais tauschen), dann den Not-Aus entriegeln.",
        act=lambda hw: (hw.world.free_output(stirrer), hw.world.release_estop()),
    )
    c.wait_until(lambda s: not s.estop_pressed, bench.patience_s)
    bench.wait()
    c.acknowledge()
    status = bench.wait()
    e.check(
        f"{where}: nach der Behebung lässt sich quittieren, das Gerät ist wieder im Leerlauf",
        status.state is State.IDLE and status.alarm_text is None and bench.nothing_runs(),
    )


def t12(bench: Bench, e: Entry) -> None:
    if _wanted(bench, "sensor"):
        _t12_sensor(bench, e)
    if _wanted(bench, "kamera"):
        _t12_camera(bench, e)
    if _wanted(bench, "dashboard"):
        _t12_dashboard(bench, e)
    if _wanted(bench, "ausgang"):
        _t12_output(bench, e)


# T13 -----------------------------------------------------------------------------


def t13(bench: Bench, e: Entry) -> None:
    limit = bench.settings.protokoll.status_delay_s
    bench.require("pump", "sensor", "model")
    patch, _ = bench.reachable_patch()
    target = patch.lab.to_hex()
    bench.restart(watched=True, sim_speed=_SIM_SPEED_DASHBOARD)
    dashboard, url = _serve(bench)
    # Two browsers: the laptop of the person (in simulation a stand-in), and
    # one on the device itself that only measures when each status arrives.
    laptop = Browser(dashboard, bench.settings.api.heartbeat_interval_s)
    probe = Browser(dashboard, None)
    try:
        c = bench.controller
        published: dict[int, float] = {}
        c.subscribe(lambda status: published.setdefault(status.revision, time.monotonic()))
        probe.open()

        bench.person.do(
            f"Laptop mit dem WLAN «kleX» verbinden (kein Internet, kein Netzwerkkabel) und im "
            f"Browser {url} öffnen. Leeren Becher einsetzen.",
            act=lambda hw: (hw.world.empty_cup(), laptop.open()),
        )
        reachable = bench.person.see(
            "Zeigt der Browser das Dashboard mit dem Zustand «Leerlauf»?",
            truth=lambda hw: (
                dashboard.get("/")[0] == 200 and dashboard.get("/api/status")[0] == 200
            ),
        )
        e.check("Dashboard im WLAN des Geräts erreichbar, ohne Internet", reachable)

        def start(hw) -> None:
            dashboard.post("set_target", {"hex": target})
            c.wait_idle(bench.patience_s)
            dashboard.post("start_mix")

        bench.person.do(
            f"Im Dashboard, Ansicht «Mischen»: Hex {target} eingeben, «Rezept berechnen», dann "
            "«Mischen starten». Danach Dashboard und Statusdisplay beobachten.",
            act=start,
        )
        c.wait_until(lambda s: s.state is State.DOSE, 120.0)
        same_running = bench.person.see(
            "Zeigen Dashboard und Statusdisplay denselben Zustand («Dosieren»)?",
            truth=lambda hw: hw.display.current.state == c.status().state.value,
        )
        bench.person.now(
            "Im Dashboard «Vorgang abbrechen» klicken!", act=lambda hw: dashboard.post("abort")
        )
        status = c.wait_until(
            lambda s: s.state is State.ABORT and not s.busy and not s.stopping, bench.patience_s
        )
        same_stopped = bench.person.see(
            f"Zeigen Dashboard und Statusdisplay beide «Abbruch» und «{status.reason_text}»?",
            truth=_display_shows(State.ABORT, status.reason_text),
        )
        events = bench.db.list_events(limit=5, kind=EventKind.ABORT)
        e.check(
            "Der Vorgang lässt sich über das Dashboard abbrechen, der Abbruch ist protokolliert",
            status.end_reason is EndReason.USER_ABORT
            and bool(events)
            and events[0].run_id == status.run_id
            and bench.nothing_runs(),
        )
        e.check(
            "Das Statusdisplay zeigt denselben Zustand wie das Dashboard",
            same_running and same_stopped,
        )
        bench.person.do(
            "Im Dashboard «Quittieren» klicken.", act=lambda hw: dashboard.post("acknowledge")
        )
        final = c.wait_until(lambda s: s.state is State.IDLE and not s.busy, bench.patience_s)

        # Give the last status the time it is allowed before judging it.
        time.sleep(limit)
        delays = [at - published[rev] for at, rev in probe.arrivals if rev in published]
        worst = max(delays, default=float("inf"))
        arrived = bool(probe.arrivals) and probe.arrivals[-1][1] >= final.revision
        seen = bench.person.see(
            "Erschien jeder Zustandswechsel im Dashboard ohne merkliche Verzögerung "
            "(unter einer Sekunde)?",
            truth=lambda hw: arrived and worst <= limit,
        )
        e.fact("Adresse des Dashboards", url)
        e.fact("Statusmeldungen am Messanschluss", len(delays))
        e.fact("Grösste Verzögerung einer Statusmeldung", f"{1000 * worst:.0f} ms")
        e.check(
            "Zustandsänderungen sind innerhalb der Frist im Dashboard sichtbar",
            seen and arrived and worst <= limit,
            limit=f"{limit:g} s",
            setting="protokoll.status_delay_s",
        )
        e.note(
            "Die Verzögerung ist auf dem Gerät selbst gemessen, vom Melden der Steuerung bis "
            "zum Eintreffen an einem zweiten, lokalen Anschluss des Dashboards. Den Weg über "
            "das WLAN bis zum Laptop beurteilt die Person am Gerät."
        )
        if not bench.simulated:
            e.note(
                "Im Betrieb liefert der Dienst das Dashboard unter http://10.42.0.1 (Port 80). "
                "Für diesen Test ist der Dienst angehalten, und das Protokollprogramm liefert "
                "dasselbe Dashboard unter der oben genannten Adresse."
            )
    finally:
        laptop.close()
        probe.close()
        dashboard.stop()
        bench.restart()


# T14 -----------------------------------------------------------------------------


def t14(bench: Bench, e: Entry) -> None:
    mixing = bench.settings.mixing
    c = bench.controller
    bench.require("pump", "camera", "sensor", "model")
    patch, _ = bench.reachable_patch()
    rows = []
    for number in range(1, bench.settings.protokoll.full_runs + 1):
        bench.person.do(
            f"Lauf {number}: Gegenstand in die Fotobox legen, Tür schliessen, leeren Becher "
            "einsetzen.",
            act=lambda hw: (
                hw.world.empty_cup(),
                setattr(hw.world, "scene", ObjectScene(((patch.lab, 1.0),))),
            ),
        )
        c.capture()
        status = bench.done()
        source = "Kamera"
        choice = next(
            (
                index
                for index, candidate in enumerate(status.candidates)
                if c.optimizer.first_recipe(candidate.lab).reachable
            ),
            None,
        )
        if choice is not None:
            c.select_colour(choice)
            status = bench.done()
        if choice is None or not status.allows("start_mix"):
            # Nothing mixable in the box: the run is timed with a card colour.
            source = f"Eingabe (Feld {patch.name})"
            status = _prepare_mix(bench, patch.lab, f"card:{patch.name}")
        c.start_mix()
        status = bench.done()
        run = bench.db.get_run(status.run_id)
        total_s = (run.finished_at - run.started_at).total_seconds()
        first_s = status.history[0].duration_s
        rows.append(
            {
                "Lauf": number,
                "Zielfarbe": f"{_lab(status.target)} ({source})",
                "Erstmischung s": round(first_s, 1),
                "Gesamtzeit s": round(total_s, 1),
                "Durchgänge": len(status.history),
                "Delta E am Ende": status.last_delta_e,
                "Ergebnis": status.reason_text,
            }
        )
        c.reset()
    bench.person.do(
        "Gegenstand entnehmen.", act=lambda hw: setattr(hw.world, "scene", ObjectScene())
    )
    e.table("Vollständige Abläufe von der Erfassung bis zum Ergebnis", rows)
    slowest = max(r["Erstmischung s"] for r in rows)
    e.check(
        f"Erstmischung (Dosieren, Rühren, erste Messung): längste Dauer {slowest:.0f} s",
        slowest <= mixing.first_mix_max_time_s,
        limit=f"{mixing.first_mix_max_time_s:g} s",
        setting="mixing.first_mix_max_time_s",
    )
    longest = max(r["Gesamtzeit s"] for r in rows)
    e.check(
        f"Gesamtzeit innerhalb der Grenze aus F44: längste Dauer {longest:.0f} s",
        longest <= mixing.max_total_time_s,
        limit=f"{mixing.max_total_time_s:g} s",
        setting="mixing.max_total_time_s",
    )
    e.note(
        "«F01 bis F73 erfüllt» ist die Gesamtabnahme nach dem Einbau und wird mit der Tabelle "
        "in docs/abweichungen.md von Hand beurteilt."
    )


# T15 -----------------------------------------------------------------------------


def t15(bench: Bench, e: Entry) -> None:
    wanted = bench.settings.protokoll.capture_additions
    c = bench.controller
    bench.require("pump", "sensor", "model")

    base = f"T15-{bench.stamp()}"
    bench.person.do("Leeren Becher einsetzen (Datenerfassung).", act=_empty_cup)
    c.start_data_capture(series=base, random=True, seed=1)
    series = c.status().data_capture.series
    for _ in range(wanted):
        c.add_data_point()
        bench.done()
    c.end_session()
    records = bench.db.list_data_points(series)
    totals = [total_ml(r.point.volumes_ml) for r in records]
    e.table(
        f"Datenpunkte der Serie {series}",
        [
            {
                "Nr.": number,
                "Becher ml je Kanal": ", ".join(f"{v:.1f}" for v in r.point.volumes_ml),
                "Summe ml": round(total, 1),
                "Gemessen L / a / b": _lab(r.point.lab),
                "Sensorkanäle": "ja" if r.point.channels else "nein",
            }
            for number, (r, total) in enumerate(zip(records, totals, strict=True), start=1)
        ],
    )
    e.check(
        f"{wanted} kumulative Zugaben in einem Becher, nach jeder gemessen und gespeichert",
        len(records) == wanted
        and totals == sorted(totals)
        and len(set(totals)) == wanted
        and all(r.point.channels for r in records),
    )

    count = bench.settings.selftest.targets_per_run
    info = _run_selftest(bench, count)
    e.table("Selbsttest", _selftest_rows(info))
    runs = bench.db.list_runs(series=info.series)
    complete = all(
        run.mode is RunMode.SELFTEST
        and run.end_reason is not None
        and all(r.measured is not None for r in bench.db.list_rounds(run.id))
        for run in runs
    )
    e.check(
        f"Selbsttest mit {count} Zielfarben läuft ohne Eingriff in die Steuerung "
        "(nur Becherwechsel)",
        len(info.results) == count and info.finished,
        limit=f"{count} Zielfarben",
        setting="selftest.targets_per_run",
    )
    e.check(
        "Jeder Vorgang des Selbsttests ist mit Delta E pro Durchgang und Ergebnis gespeichert",
        len(runs) == count and complete,
    )

    # Exportable: the same CSV files the view «Protokoll» of the dashboard offers.
    delimiter = bench.settings.api.csv_delimiter

    def rows(text: str) -> list[dict[str, str]]:
        return list(csv.DictReader(io.StringIO(text.lstrip("\ufeff")), delimiter=delimiter))

    points = [
        row
        for row in rows(data_points_csv(bench.db, bench.settings))
        if row["Serie (Becher)"] == series
    ]
    exported = [
        row for row in rows(runs_csv(bench.db, bench.settings)) if row["Serie"] == info.series
    ]
    rounds = sum(result.rounds for result in info.results)
    e.fact("Export Datenpunkte", f"{len(points)} Zeilen der Serie {series}")
    e.fact("Export Vorgänge", f"{len(exported)} Zeilen der Serie {info.series}")
    e.check(
        "Datenpunkte und Selbsttest stehen vollständig im CSV-Export",
        len(points) == wanted
        and len(exported) == rounds
        and all(row["Delta E"] and row["Gemessen L"] for row in exported),
    )


# T17 -----------------------------------------------------------------------------


def t17(bench: Bench, e: Entry) -> None:
    p = bench.settings.protokoll
    tolerance = bench.settings.dosing.tolerance
    limit = bench.settings.model.repeat_mix_delta_e
    c = bench.controller
    bench.require("pump", "sensor")
    rows = []
    first = True
    for number, recipe in enumerate(p.repeat_recipes, start=1):
        labs, volumes_ok = [], True
        wanted_ml = total_ml(recipe)
        for repeat in range(1, p.repeat_count + 1):
            bench.person.do(
                f"Leeren Becher einsetzen (Rezept {number}, Wiederholung {repeat} "
                f"von {p.repeat_count}).",
                act=_empty_cup,
            )
            if first:
                c.start_data_capture(series=f"T17-{bench.stamp()}", random=True)
                first = False
            else:
                c.confirm_cup_change()
            c.add_data_point(recipe)
            measured = bench.done().last_measurement
            true_ml = bench.person.read(
                "Menge im Becher in ml (Messzylinder oder Waage)",
                truth=lambda hw: hw.world.total_volume(),
            )
            labs.append(measured)
            volumes_ok = volumes_ok and abs(true_ml - wanted_ml) <= tolerance * wanted_ml
            rows.append(
                {
                    "Rezept": number,
                    "ml je Kanal": ", ".join(f"{v:g}" for v in recipe),
                    "Wiederholung": repeat,
                    "Volumen ml": round(true_ml, 2),
                    "Gemessen L / a / b": _lab(measured),
                    "Delta E zur ersten": round(measured.delta_e(labs[0]), 2),
                }
            )
        spread = _spread(labs)
        e.check(
            f"Rezept {number}: Volumen jeder Wiederholung innerhalb der Toleranz aus T03",
            volumes_ok,
            limit=f"±{100 * tolerance:g} %",
            setting="dosing.tolerance",
        )
        e.check(
            f"Rezept {number}: Farbabweichung zwischen den Wiederholungen Delta E {spread:.2f}",
            spread < limit,
            limit=f"unter Delta E {limit:g}",
            setting="model.repeat_mix_delta_e",
        )
    c.end_session()
    e.table("Wiederholte Rezepte", rows)


CHECKS: dict[str, Check] = {
    check.id: check
    for check in (
        Check("T02", "Pumpen einzeln, Start im Leerlauf", "F30, F06", t02),
        Check("T03", "Dosiergenauigkeit", "F31, F34", t03),
        Check("T04", "Wiederholbarkeit der Farberfassung", "F10 bis F14", t04),
        Check("T05", "Wiederholbarkeit der Sensormessung", "F40, F41", t05),
        Check("T06", "Mischmodell: Training, Prüfung, Vergleich", "F20, F24", t06),
        Check("T07", "Referenzfarben mischen", "F42 bis F46", t07),
        Check("T08", "Nicht erreichbare Farbe und Abbruchgrenzen", "F22, F44", t08),
        Check("T09", "Vermischung", "F33", t09),
        Check("T11", "Not-Aus", "F60 bis F62", t11),
        Check("T12", "Störungen", "F63", t12, steps=("sensor", "kamera", "dashboard", "ausgang")),
        Check("T13", "Dashboard und Statusdisplay", "F02, F04, F05, Q06", t13),
        Check("T14", "Gesamtablauf und Zeit", "Q01, Gesamtablauf", t14),
        Check("T15", "Datenerfassung und Selbsttest", "F51, F52", t15),
        Check("T17", "Wiederholbarkeit von Rezepten", "F31, F46", t17),
    )
}
