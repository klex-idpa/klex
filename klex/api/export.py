"""CSV exports of the protocol (F45, T15).

Three tables: runs with their rounds, data points, and the event log. The
files open in a spreadsheet as they are: UTF-8 with a byte order mark, the
separator from ``api.csv_delimiter``, numbers with a decimal point.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any

from klex.api.db import Database, RunRecord
from klex.color.lab import Lab
from klex.config import Settings
from klex.control import END_REASON_TEXT, EndReason
from klex.hal.interfaces import SPECTRAL_WAVELENGTHS_NM

_PAGE = 200
_ALL = 2**31 - 1

MODE_TEXT = {"mix": "Mischbetrieb", "selftest": "Selbsttest"}


def reason_text(reason: str | None) -> str:
    if reason is None:
        return ""
    try:
        return END_REASON_TEXT[EndReason(reason)]
    except ValueError:
        return reason


def _num(value: float | None) -> str:
    return "" if value is None else f"{value:.4f}".rstrip("0").rstrip(".")


def _time(value: datetime | None) -> str:
    return "" if value is None else value.isoformat(timespec="seconds")


def _lab(lab: Lab | None) -> list[str]:
    if lab is None:
        return ["", "", "", ""]
    return [_num(lab.L), _num(lab.a), _num(lab.b), lab.to_hex()]


def _volumes(volumes: Sequence[float] | None, count: int) -> list[str]:
    return [""] * count if volumes is None else [_num(v) for v in volumes]


def _write(settings: Settings, header: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, delimiter=settings.api.csv_delimiter, lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows(rows)
    # The byte order mark makes spreadsheets read the umlauts correctly.
    return "﻿" + out.getvalue()


def all_runs(db: Database) -> list[RunRecord]:
    """Every run, oldest first."""
    runs: list[RunRecord] = []
    offset = 0
    while True:
        page = db.list_runs(limit=_PAGE, offset=offset)
        runs.extend(page)
        if len(page) < _PAGE:
            break
        offset += _PAGE
    return runs[::-1]


def runs_csv(db: Database, settings: Settings, run_id: int | None = None) -> str:
    """One line per round; the columns of the run repeat on each of its lines.

    A run without a round (refused as not reachable, F22) has one line.
    """
    labels = settings.channels.labels
    header = [
        "Vorgang",
        "Betriebsart",
        "Serie",
        "Start",
        "Ende",
        "Ziel L",
        "Ziel a",
        "Ziel b",
        "Ziel Hex",
        "Herkunft Zielfarbe",
        *[f"Rezept {label} ml" for label in labels],
        "Erwartete Abweichung Delta E",
        "Ergebnis",
        "Ergebnis Text",
        "Delta E am Ende",
        "Durchgang",
        "Zeitstempel Durchgang",
        *[f"Dosiert {label} ml" for label in labels],
        *[f"Becher {label} ml" for label in labels],
        "Becher gesamt ml",
        "Gemessen L",
        "Gemessen a",
        "Gemessen b",
        "Gemessen Hex",
        "Delta E",
        "Ausgang Durchgang",
    ]
    n = len(labels)
    runs = all_runs(db) if run_id is None else [db.get_run(run_id)]
    rows: list[list[str]] = []
    for run in runs:
        head = [
            str(run.id),
            MODE_TEXT.get(str(run.mode), str(run.mode)),
            run.series or "",
            _time(run.started_at),
            _time(run.finished_at),
            *_lab(run.target),
            run.target_source,
            *_volumes(run.recipe_ml, n),
            _num(run.expected_delta_e),
            run.end_reason or "",
            reason_text(run.end_reason),
            _num(run.final_delta_e),
        ]
        rounds = db.list_rounds(run.id)
        if not rounds:
            rows.append([*head, *[""] * (2 + 2 * n + 7)])
        for r in rounds:
            rows.append(
                [
                    *head,
                    str(r.number),
                    _time(r.created_at),
                    *_volumes(r.dosed_ml, n),
                    *_volumes(r.cup_ml, n),
                    _num(sum(r.cup_ml)),
                    *_lab(r.measured),
                    _num(r.delta_e),
                    reason_text(r.outcome),
                ]
            )
    return _write(settings, header, rows)


def data_points_csv(db: Database, settings: Settings) -> str:
    labels = settings.channels.labels
    sensor_names = [*[f"F{i + 1} {nm} nm" for i, nm in enumerate(SPECTRAL_WAVELENGTHS_NM)]]
    sensor_names += ["Clear", "NIR"]
    header = [
        "Datenpunkt",
        "Zeitstempel",
        "Serie (Becher)",
        "Quelle",
        *[f"Becher {label} ml" for label in labels],
        "Becher gesamt ml",
        "Gemessen L",
        "Gemessen a",
        "Gemessen b",
        "Gemessen Hex",
        *[f"Kanal {name}" for name in sensor_names],
    ]
    rows = []
    for record in db.list_data_points():
        point = record.point
        rows.append(
            [
                str(record.id),
                _time(record.created_at),
                record.series,
                record.source,
                *_volumes(point.volumes_ml, len(labels)),
                _num(sum(point.volumes_ml)),
                *_lab(point.lab),
                *_volumes(point.channels, len(sensor_names)),
            ]
        )
    return _write(settings, header, rows)


def events_csv(db: Database, settings: Settings) -> str:
    header = ["Ereignis", "Zeitstempel", "Art", "Meldung", "Vorgang", "Details"]
    rows = [
        [
            str(event.id),
            _time(event.created_at),
            event.kind,
            event.message,
            "" if event.run_id is None else str(event.run_id),
            "" if event.details is None else json.dumps(event.details, ensure_ascii=False),
        ]
        for event in reversed(db.list_events(limit=_ALL))
    ]
    return _write(settings, header, rows)
