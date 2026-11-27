"""Carries out tests on a bench and writes their protocol entries."""

from __future__ import annotations

import logging
import os
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from klex.api.db import CalibrationKind, Database
from klex.config import Settings
from klex.control import CommandError
from klex.hal import hardware_mode
from klex.protokoll.bench import Bench, NotRunnable, Stopped
from klex.protokoll.checks import Check
from klex.protokoll.entry import Entry, ProtocolWriter, Result, software_version
from klex.protokoll.forms import Form
from klex.protokoll.person import ConsolePerson, Person, SimPerson

log = logging.getLogger(__name__)

OUTPUT_FOLDER = "protokoll"


def output_directory(settings: Settings) -> Path:
    return settings.paths.data_dir / OUTPUT_FOLDER


def make_person(name: str, simulated: bool, say: Callable[[str], None] | None = None) -> Person:
    return SimPerson(name, say) if simulated else ConsolePerson(name)


@contextmanager
def open_bench(
    settings: Settings,
    person: Person,
    optics: str | None = None,
    workdir: Path | None = None,
) -> Iterator[Bench]:
    """The device for a protocol run, started and ready in Leerlauf.

    On the real device this is the device as it stands, with its own database
    and calibrations. In simulation it is a fresh device in ``workdir`` (a
    temporary folder if none is given), calibrated and trained on the spot,
    so that a simulated run never touches the data of a real one.
    """
    from klex.hal.sim import ENV_SIM_OPTICS

    simulated = hardware_mode() == "sim"
    previous = os.environ.get(ENV_SIM_OPTICS)
    if simulated and optics:
        os.environ[ENV_SIM_OPTICS] = optics
    temporary = None
    try:
        if simulated:
            if workdir is None:
                temporary = tempfile.TemporaryDirectory(prefix="klex-protokoll-")
                workdir = Path(temporary.name)
            settings = settings.with_overrides({"paths": {"data_dir": str(workdir)}})
        settings.paths.data_dir.mkdir(parents=True, exist_ok=True)
        db = Database(settings.paths.database)
        bench = Bench(settings, db, person)
        bench.start()
        try:
            if simulated and db.latest_calibration(CalibrationKind.PUMP) is None:
                from klex.protokoll.prepare import prepare_simulated_device

                person.tell("Simuliertes Gerät wird kalibriert und das Mischmodell erstellt.")
                person.tell(prepare_simulated_device(bench))
            yield bench
        finally:
            bench.stop()
    finally:
        if simulated and optics:
            if previous is None:
                os.environ.pop(ENV_SIM_OPTICS, None)
            else:
                os.environ[ENV_SIM_OPTICS] = previous
        if temporary is not None:
            temporary.cleanup()


def run_check(bench: Bench, check: Check, writer: ProtocolWriter | None = None) -> Entry:
    """Carry out one test, bring the device back to Leerlauf, store the entry."""
    entry = Entry(
        test=check.id,
        title=check.title,
        requirements=check.requirements,
        started_at=datetime.now().astimezone(),
        software=software_version(),
        operator=bench.person.name,
        device=bench.device_text,
    )
    started = time.monotonic()
    try:
        check.run(bench, entry)
        entry.conclude()
    except NotRunnable as reason:
        entry.result = Result.NOT_RUN
        entry.note(str(reason))
    except Stopped as reason:
        entry.result = Result.FAILED
        entry.note(f"Abgebrochen: Das Gerät ging in den Zustand Abbruch ({reason}).")
    except CommandError as error:
        entry.result = Result.FAILED
        entry.note(f"Abgebrochen: Die Steuerung hat einen Befehl abgelehnt ({error})")
    except TimeoutError:
        entry.result = Result.FAILED
        entry.note("Abgebrochen: Ein Ablauf wurde nicht in der erwarteten Zeit fertig.")
    except Exception as error:
        log.exception("test %s failed", check.id)
        entry.result = Result.FAILED
        entry.note(f"Abgebrochen wegen eines Fehlers: {error!r}")
    finally:
        entry.duration_s = time.monotonic() - started
        try:
            bench.recover()
        except Exception:
            log.exception("could not bring the device back to Leerlauf")
    if writer is not None:
        writer.append(entry)
    return entry


def form_entry(form: Form, operator: str) -> Entry:
    """A form as a protocol line, so that the machine-readable file lists it too."""
    return Entry(
        test=form.id,
        title=form.title,
        requirements=form.requirements,
        started_at=datetime.now().astimezone(),
        software=software_version(),
        operator=operator,
        device="von Hand",
        result=Result.FORM,
    )
