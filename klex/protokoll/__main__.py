"""Test protocol runner: ``uv run python -m klex.protokoll <Test> [...]``.

Examples::

    uv run python -m klex.protokoll liste
    uv run python -m klex.protokoll T03 --wer "Vorname Name"
    uv run python -m klex.protokoll alle
    uv run python -m klex.protokoll T12 --schritt kamera
    uv run python -m klex.protokoll T01            # empty form
    KLEX_SIM_OPTICS=path uv run python -m klex.protokoll alle

Off the Pi the simulated device is used (``KLEX_HW=sim``), on the Pi the real
one. There the service has to be stopped first, because only one program can
hold the hardware: ``sudo systemctl stop klex``.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from klex.config import ConfigError, load_settings
from klex.hal import hardware_mode
from klex.protokoll.checks import CHECKS
from klex.protokoll.entry import ProtocolWriter, Result
from klex.protokoll.forms import FORMS, all_forms_markdown
from klex.protokoll.runner import (
    form_entry,
    make_person,
    open_bench,
    output_directory,
    run_check,
)

ALL = "alle"
LIST = "liste"
FORMS_COMMAND = "formulare"


def _list_text() -> str:
    lines = ["Tests, die das Programm durchführt und protokolliert:"]
    lines += [
        f"  {c.id}  {c.title} ({c.requirements})"
        + (f", Schritte: {', '.join(c.steps)}" if c.steps else "")
        for c in CHECKS.values()
    ]
    lines += ["", "Leere Formulare für Tests ohne Softwareteil:"]
    lines += [f"  {f.id}  {f.title} ({f.requirements})" for f in FORMS.values()]
    lines += ["", f"«{ALL}» führt alle Tests der ersten Liste durch, «{FORMS_COMMAND}» schreibt "
              "alle Formulare."]  # fmt: skip
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m klex.protokoll",
        description="Führt Tests aus Kapitel 8 durch und schreibt das Testprotokoll.",
    )
    parser.add_argument(
        "tests",
        nargs="+",
        metavar="TEST",
        help=f"Test-ID (zum Beispiel T03), «{ALL}», «{LIST}» oder «{FORMS_COMMAND}»",
    )
    parser.add_argument("--wer", help="Name der Person, die den Test durchführt")
    parser.add_argument(
        "--optik", choices=("shares", "path"), help="nur Simulator: Optik des Bechers"
    )
    parser.add_argument("--schritt", nargs="+", help="nur diese Schritte eines Tests (T12)")
    parser.add_argument("--ausgabe", help="Ordner für das Protokoll (Standard: <Daten>/protokoll)")
    args = parser.parse_args(argv)

    wanted = [name if name in (ALL, LIST, FORMS_COMMAND) else name.upper() for name in args.tests]
    if LIST in wanted:
        print(_list_text())
        return 0
    unknown = [n for n in wanted if n not in (ALL, FORMS_COMMAND, *CHECKS, *FORMS)]
    if unknown:
        print(f"Unbekannter Test: {', '.join(unknown)}\n\n{_list_text()}", file=sys.stderr)
        return 2

    try:
        settings = load_settings()
    except ConfigError as error:
        print(f"Fehler in den Einstellungen: {error}", file=sys.stderr)
        return 2
    simulated = hardware_mode() == "sim"
    directory = output_directory(settings)
    if args.ausgabe:
        directory = Path(args.ausgabe).expanduser()
    writer = ProtocolWriter(directory)
    # Tracebacks of the control layer belong into a file, not between the prompts.
    directory.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=directory / "protokoll.log", level=logging.WARNING)

    operator = args.wer
    if not operator and sys.stdin.isatty():
        operator = input("Durchgeführt von (Name): ").strip()
    operator = operator or "nicht angegeben"

    if FORMS_COMMAND in wanted:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "testformulare.md"
        path.write_text(all_forms_markdown(), encoding="utf-8")
        print(f"Formulare geschrieben: {path}")
    forms = [FORMS[n] for n in wanted if n in FORMS]
    for form in forms:
        directory.mkdir(parents=True, exist_ok=True)
        with writer.markdown.open("a", encoding="utf-8") as file:
            file.write(form.to_markdown())
        with writer.data.open("a", encoding="utf-8") as file:
            file.write(json.dumps(form_entry(form, operator).to_dict(), ensure_ascii=False) + "\n")
        print(form.to_markdown())
        print(f"Leeres Formular {form.id} angehängt an {writer.markdown}")

    checks = list(CHECKS.values()) if ALL in wanted else [CHECKS[n] for n in wanted if n in CHECKS]
    if not checks:
        return 0

    steps = None
    if args.schritt:
        steps = frozenset(step.lower() for step in args.schritt)
        known = {step for check in checks for step in check.steps}
        if not steps <= known:
            print(
                f"Unbekannter Schritt. Möglich: {', '.join(sorted(known)) or 'keine'}",
                file=sys.stderr,
            )
            return 2

    person = make_person(operator, simulated, say=print)
    print(f"Gerät: {'Simulator' if simulated else 'echtes Gerät'}. Protokoll: {writer.markdown}")
    if not simulated:
        person.do(
            "Der Dienst «klex» muss angehalten sein, sonst ist die Hardware belegt: "
            "sudo systemctl stop klex"
        )
    entries = []
    with open_bench(settings, person, args.optik) as bench:
        bench.steps = steps
        for check in checks:
            print(f"\n=== {check.id} {check.title} ({check.requirements}) ===")
            entry = run_check(bench, check, writer)
            entries.append(entry)
            for criterion in entry.criteria:
                print(f"  [{'ja' if criterion.passed else 'NEIN'}] {criterion.text}")
            for note in entry.notes:
                print(f"  Bemerkung: {note}")
            print(f"  Ergebnis {check.id}: {entry.result.value} ({entry.duration_s:.0f} s)")

    print("\nZusammenfassung")
    for entry in entries:
        print(f"  {entry.test}  {entry.result.value}")
    print(f"\nProtokoll: {writer.markdown}\nDaten:     {writer.data}")
    return 0 if all(entry.result is Result.PASSED for entry in entries) else 1


if __name__ == "__main__":
    raise SystemExit(main())
