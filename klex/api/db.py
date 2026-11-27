"""SQLite storage: calibrations, data points, runs with their rounds, events.

One ``Database`` object may be shared between threads (web server and control
flow). Times are stored as ISO 8601 text in UTC, volumes in ml, colours as
CIELAB (D65).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from klex.color.lab import Lab
from klex.color.mix import Volumes, as_volumes
from klex.color.model import DataPoint

# One entry per schema version. Never edit an entry that has been merged:
# append a new one, existing databases are upgraded step by step.
_MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE calibrations (
        id INTEGER PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('pump', 'camera', 'sensor')),
        created_at TEXT NOT NULL,
        data TEXT NOT NULL,
        note TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX calibrations_kind ON calibrations (kind, id);

    CREATE TABLE data_points (
        id INTEGER PRIMARY KEY,
        created_at TEXT NOT NULL,
        series TEXT NOT NULL,
        volumes TEXT NOT NULL,
        lab_l REAL NOT NULL,
        lab_a REAL NOT NULL,
        lab_b REAL NOT NULL,
        channels TEXT,
        source TEXT NOT NULL DEFAULT ''
    );

    CREATE TABLE runs (
        id INTEGER PRIMARY KEY,
        mode TEXT NOT NULL CHECK (mode IN ('mix', 'selftest')),
        series TEXT,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        target_l REAL NOT NULL,
        target_a REAL NOT NULL,
        target_b REAL NOT NULL,
        target_source TEXT NOT NULL DEFAULT '',
        recipe TEXT,
        expected_delta_e REAL,
        end_reason TEXT,
        final_delta_e REAL
    );

    CREATE TABLE rounds (
        id INTEGER PRIMARY KEY,
        run_id INTEGER NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
        number INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        dosed TEXT NOT NULL,
        cup TEXT NOT NULL,
        measured_l REAL,
        measured_a REAL,
        measured_b REAL,
        delta_e REAL,
        outcome TEXT,
        UNIQUE (run_id, number)
    );

    CREATE TABLE events (
        id INTEGER PRIMARY KEY,
        created_at TEXT NOT NULL,
        kind TEXT NOT NULL,
        message TEXT NOT NULL,
        run_id INTEGER REFERENCES runs (id) ON DELETE SET NULL,
        details TEXT
    );
    CREATE INDEX events_created ON events (created_at);
    """,
)

SCHEMA_VERSION = len(_MIGRATIONS)


class CalibrationKind(StrEnum):
    PUMP = "pump"  # data: PumpCalibration.to_dict()
    CAMERA = "camera"  # data: CameraCalibration.to_dict()
    SENSOR = "sensor"  # data: SensorCalibration.to_dict()


class RunMode(StrEnum):
    MIX = "mix"  # Mischbetrieb (F50)
    SELFTEST = "selftest"  # one target colour of a self-test (F52)


class EventKind(StrEnum):
    EMERGENCY_STOP = "emergency_stop"  # F61
    FAULT = "fault"  # F63
    ABORT = "abort"  # F05
    ACKNOWLEDGE = "acknowledge"  # F62
    INFO = "info"


@dataclass(frozen=True)
class CalibrationRecord:
    id: int
    kind: CalibrationKind
    created_at: datetime
    data: dict[str, Any]
    note: str


@dataclass(frozen=True)
class DataPointRecord:
    id: int
    created_at: datetime
    series: str  # points measured cumulatively in the same cup share a series
    point: DataPoint
    source: str  # free text, for example "random" or "manual"


@dataclass(frozen=True)
class RunRecord:
    id: int
    mode: RunMode
    series: str | None  # groups the runs of one self-test
    started_at: datetime
    finished_at: datetime | None
    target: Lab
    target_source: str  # for example "camera", "hex", "card:blue"
    recipe_ml: Volumes | None  # first mix
    expected_delta_e: float | None
    end_reason: str | None  # a klex.control.EndReason value, None while running
    final_delta_e: float | None


@dataclass(frozen=True)
class RoundRecord:
    id: int
    run_id: int
    number: int  # 1 is the first mix, 2 the first correction
    created_at: datetime
    dosed_ml: Volumes  # added in this round
    cup_ml: Volumes  # whole cup content after this round
    measured: Lab | None  # None if the round was aborted before measuring
    delta_e: float | None
    outcome: str | None  # EndReason value if the run ended in this round


@dataclass(frozen=True)
class EventRecord:
    id: int
    created_at: datetime
    kind: str
    message: str  # German, shown in the dashboard
    run_id: int | None
    details: dict[str, Any] | None


class DatabaseError(RuntimeError):
    pass


def _stamp(at: datetime | None) -> str:
    moment = at or datetime.now(UTC)
    if moment.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware")
    return moment.astimezone(UTC).isoformat(timespec="milliseconds")


def _time(text: str | None) -> datetime | None:
    return None if text is None else datetime.fromisoformat(text)


def _lab(row: sqlite3.Row, prefix: str) -> Lab | None:
    if row[f"{prefix}_l"] is None:
        return None
    return Lab(row[f"{prefix}_l"], row[f"{prefix}_a"], row[f"{prefix}_b"])


def _volumes(text: str | None) -> Volumes | None:
    return None if text is None else as_volumes(json.loads(text))


class Database:
    def __init__(self, path: Path | str) -> None:
        """Open or create the database. ``":memory:"`` gives a throwaway one."""
        self.path = path
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        if str(path) != ":memory:":
            self._db.execute("PRAGMA journal_mode = WAL")
        self._migrate()

    def _migrate(self) -> None:
        with self._lock:
            version = self.schema_version()
            if version > SCHEMA_VERSION:
                raise DatabaseError(
                    f"database has schema version {version}, "
                    f"this software only knows {SCHEMA_VERSION}"
                )
            for number in range(version, SCHEMA_VERSION):
                self._db.executescript(
                    f"BEGIN;\n{_MIGRATIONS[number]}\nPRAGMA user_version = {number + 1};\nCOMMIT;"
                )

    def schema_version(self) -> int:
        with self._lock:
            return int(self._db.execute("PRAGMA user_version").fetchone()[0])

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _insert(self, sql: str, values: Sequence[Any]) -> int:
        with self._lock:
            cursor = self._db.execute(sql, values)
            return int(cursor.lastrowid)

    def _rows(self, sql: str, values: Sequence[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, values).fetchall()

    # Calibrations (F53) ------------------------------------------------------

    def save_calibration(
        self,
        kind: CalibrationKind,
        data: dict[str, Any],
        at: datetime | None = None,
        note: str = "",
    ) -> int:
        """Store a calibration. Older ones are kept; the newest one is in use."""
        return self._insert(
            "INSERT INTO calibrations (kind, created_at, data, note) VALUES (?, ?, ?, ?)",
            (CalibrationKind(kind).value, _stamp(at), json.dumps(data), note),
        )

    def latest_calibration(self, kind: CalibrationKind) -> CalibrationRecord | None:
        rows = self._rows(
            "SELECT * FROM calibrations WHERE kind = ? ORDER BY id DESC LIMIT 1",
            (CalibrationKind(kind).value,),
        )
        return self._calibration(rows[0]) if rows else None

    def list_calibrations(self, kind: CalibrationKind | None = None) -> list[CalibrationRecord]:
        """Newest first."""
        if kind is None:
            rows = self._rows("SELECT * FROM calibrations ORDER BY id DESC")
        else:
            rows = self._rows(
                "SELECT * FROM calibrations WHERE kind = ? ORDER BY id DESC",
                (CalibrationKind(kind).value,),
            )
        return [self._calibration(row) for row in rows]

    @staticmethod
    def _calibration(row: sqlite3.Row) -> CalibrationRecord:
        return CalibrationRecord(
            id=row["id"],
            kind=CalibrationKind(row["kind"]),
            created_at=_time(row["created_at"]),
            data=json.loads(row["data"]),
            note=row["note"],
        )

    # Data points (F51) -------------------------------------------------------

    def add_data_point(
        self, point: DataPoint, series: str, at: datetime | None = None, source: str = ""
    ) -> int:
        return self._insert(
            "INSERT INTO data_points (created_at, series, volumes, lab_l, lab_a, lab_b, "
            "channels, source) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                _stamp(at),
                series,
                json.dumps(point.volumes_ml),
                *point.lab.as_tuple(),
                None if point.channels is None else json.dumps(point.channels),
                source,
            ),
        )

    def list_data_points(self, series: str | None = None) -> list[DataPointRecord]:
        """Oldest first."""
        if series is None:
            rows = self._rows("SELECT * FROM data_points ORDER BY id")
        else:
            rows = self._rows("SELECT * FROM data_points WHERE series = ? ORDER BY id", (series,))
        return [
            DataPointRecord(
                id=row["id"],
                created_at=_time(row["created_at"]),
                series=row["series"],
                point=DataPoint(
                    volumes_ml=_volumes(row["volumes"]),
                    lab=_lab(row, "lab"),
                    channels=(
                        None
                        if row["channels"] is None
                        else tuple(float(v) for v in json.loads(row["channels"]))
                    ),
                ),
                source=row["source"],
            )
            for row in rows
        ]

    # Runs and rounds (F45) ---------------------------------------------------

    def start_run(
        self,
        mode: RunMode,
        target: Lab,
        target_source: str = "",
        series: str | None = None,
        at: datetime | None = None,
    ) -> int:
        return self._insert(
            "INSERT INTO runs (mode, series, started_at, target_l, target_a, target_b, "
            "target_source) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (RunMode(mode).value, series, _stamp(at), *target.as_tuple(), target_source),
        )

    def set_run_recipe(
        self, run_id: int, recipe_ml: Sequence[float], expected_delta_e: float
    ) -> None:
        self._update_run(
            run_id,
            "recipe = ?, expected_delta_e = ?",
            (json.dumps(as_volumes(recipe_ml)), float(expected_delta_e)),
        )

    def finish_run(
        self,
        run_id: int,
        end_reason: str,
        final_delta_e: float | None = None,
        at: datetime | None = None,
    ) -> None:
        self._update_run(
            run_id,
            "finished_at = ?, end_reason = ?, final_delta_e = ?",
            (_stamp(at), str(end_reason), final_delta_e),
        )

    def _update_run(self, run_id: int, assignments: str, values: Sequence[Any]) -> None:
        with self._lock:
            cursor = self._db.execute(
                f"UPDATE runs SET {assignments} WHERE id = ?", (*values, run_id)
            )
            if cursor.rowcount != 1:
                raise DatabaseError(f"unknown run: {run_id}")

    def get_run(self, run_id: int) -> RunRecord:
        rows = self._rows("SELECT * FROM runs WHERE id = ?", (run_id,))
        if not rows:
            raise DatabaseError(f"unknown run: {run_id}")
        return self._run(rows[0])

    def list_runs(
        self, limit: int = 100, offset: int = 0, series: str | None = None
    ) -> list[RunRecord]:
        """Newest first."""
        if series is None:
            rows = self._rows(
                "SELECT * FROM runs ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)
            )
        else:
            rows = self._rows(
                "SELECT * FROM runs WHERE series = ? ORDER BY id DESC LIMIT ? OFFSET ?",
                (series, limit, offset),
            )
        return [self._run(row) for row in rows]

    @staticmethod
    def _run(row: sqlite3.Row) -> RunRecord:
        return RunRecord(
            id=row["id"],
            mode=RunMode(row["mode"]),
            series=row["series"],
            started_at=_time(row["started_at"]),
            finished_at=_time(row["finished_at"]),
            target=_lab(row, "target"),
            target_source=row["target_source"],
            recipe_ml=_volumes(row["recipe"]),
            expected_delta_e=row["expected_delta_e"],
            end_reason=row["end_reason"],
            final_delta_e=row["final_delta_e"],
        )

    def add_round(
        self,
        run_id: int,
        number: int,
        dosed_ml: Sequence[float],
        cup_ml: Sequence[float],
        measured: Lab | None = None,
        delta_e: float | None = None,
        outcome: str | None = None,
        at: datetime | None = None,
    ) -> int:
        measured_values = (None, None, None) if measured is None else measured.as_tuple()
        try:
            return self._insert(
                "INSERT INTO rounds (run_id, number, created_at, dosed, cup, measured_l, "
                "measured_a, measured_b, delta_e, outcome) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    number,
                    _stamp(at),
                    json.dumps(as_volumes(dosed_ml)),
                    json.dumps(as_volumes(cup_ml)),
                    *measured_values,
                    delta_e,
                    None if outcome is None else str(outcome),
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise DatabaseError(f"cannot store round {number} of run {run_id}: {exc}") from exc

    def list_rounds(self, run_id: int) -> list[RoundRecord]:
        """In round order."""
        rows = self._rows("SELECT * FROM rounds WHERE run_id = ? ORDER BY number", (run_id,))
        return [
            RoundRecord(
                id=row["id"],
                run_id=row["run_id"],
                number=row["number"],
                created_at=_time(row["created_at"]),
                dosed_ml=_volumes(row["dosed"]),
                cup_ml=_volumes(row["cup"]),
                measured=_lab(row, "measured"),
                delta_e=row["delta_e"],
                outcome=row["outcome"],
            )
            for row in rows
        ]

    # Event log (F05, F61, F62, F63) ------------------------------------------

    def log_event(
        self,
        kind: EventKind | str,
        message: str,
        run_id: int | None = None,
        details: dict[str, Any] | None = None,
        at: datetime | None = None,
    ) -> int:
        return self._insert(
            "INSERT INTO events (created_at, kind, message, run_id, details) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                _stamp(at),
                str(kind),
                message,
                run_id,
                None if details is None else json.dumps(details),
            ),
        )

    def list_events(
        self, limit: int = 100, kind: EventKind | str | None = None, run_id: int | None = None
    ) -> list[EventRecord]:
        """Newest first."""
        where, values = [], []
        if kind is not None:
            where.append("kind = ?")
            values.append(str(kind))
        if run_id is not None:
            where.append("run_id = ?")
            values.append(run_id)
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        rows = self._rows(
            f"SELECT * FROM events {clause} ORDER BY id DESC LIMIT ?", (*values, limit)
        )
        return [
            EventRecord(
                id=row["id"],
                created_at=_time(row["created_at"]),
                kind=row["kind"],
                message=row["message"],
                run_id=row["run_id"],
                details=None if row["details"] is None else json.loads(row["details"]),
            )
            for row in rows
        ]
