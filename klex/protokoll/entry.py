"""One entry of the test protocol and the two files it is appended to.

An entry holds what chapter 8 of the Pflichtenheft asks for: test, date and
time, software version, who ran it, on which device, the measured values, the
pass criteria with their limits, and the result. Photos are added by hand.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import StrEnum
from importlib import metadata
from pathlib import Path

MARKDOWN_NAME = "testprotokoll.md"
DATA_NAME = "testprotokoll.jsonl"


class Result(StrEnum):
    PASSED = "bestanden"
    FAILED = "nicht bestanden"
    NOT_RUN = "nicht durchgeführt"
    FORM = "von Hand auszufüllen"


@dataclass(frozen=True)
class Criterion:
    text: str
    passed: bool
    limit: str = ""  # the limit as a number with its unit
    setting: str = ""  # where the limit comes from, for example "dosing.tolerance"


@dataclass
class Entry:
    test: str
    title: str
    requirements: str
    started_at: datetime
    software: str
    operator: str
    device: str
    result: Result = Result.NOT_RUN
    duration_s: float = 0.0
    # Tables of measured values: (heading, rows). All rows of one table share
    # their keys, which become the column heads.
    tables: list[tuple[str, list[dict[str, object]]]] = field(default_factory=list)
    facts: list[tuple[str, str]] = field(default_factory=list)
    criteria: list[Criterion] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    # Filling in -------------------------------------------------------------

    def table(self, heading: str, rows: list[dict[str, object]]) -> None:
        if rows:
            self.tables.append((heading, rows))

    def fact(self, name: str, value: object) -> None:
        self.facts.append((name, str(value)))

    def check(self, text: str, passed: bool, limit: str = "", setting: str = "") -> bool:
        self.criteria.append(Criterion(text, bool(passed), limit, setting))
        return bool(passed)

    def note(self, text: str) -> None:
        self.notes.append(text)

    def conclude(self) -> None:
        """Passed if there is at least one criterion and none failed."""
        ok = bool(self.criteria) and all(c.passed for c in self.criteria)
        self.result = Result.PASSED if ok else Result.FAILED

    # Output -----------------------------------------------------------------

    def to_dict(self) -> dict:
        data = asdict(self)
        data["started_at"] = self.started_at.isoformat(timespec="seconds")
        data["result"] = self.result.value
        data["tables"] = [{"heading": h, "rows": rows} for h, rows in self.tables]
        data["facts"] = [{"name": n, "value": v} for n, v in self.facts]
        return data

    def to_markdown(self) -> str:
        lines = [
            f"## {self.test} {self.title}",
            "",
            f"- Prüft: {self.requirements}",
            f"- Datum und Zeit: {self.started_at:%d.%m.%Y %H:%M:%S}",
            f"- Softwareversion: {self.software}",
            f"- Durchgeführt von: {self.operator}",
            f"- Gerät: {self.device}",
        ]
        if self.result is not Result.FORM:
            lines.append(f"- Dauer: {self.duration_s:.0f} s")
        lines += [f"- {name}: {value}" for name, value in self.facts]
        for heading, rows in self.tables:
            head = list(rows[0])
            lines += ["", f"### {heading}", ""]
            lines.append("| " + " | ".join(head) + " |")
            lines.append("|" + "---|" * len(head))
            lines += ["| " + " | ".join(_cell(row.get(k)) for k in head) + " |" for row in rows]
        if self.criteria:
            lines += [
                "",
                "### Bestehenskriterien",
                "",
                "| Kriterium | Grenzwert | Einstellung | Erfüllt |",
                "|---|---|---|---|",
            ]
            lines += [
                f"| {c.text} | {c.limit or '-'} | "
                f"{f'`{c.setting}`' if c.setting else '-'} | {'ja' if c.passed else '**nein**'} |"
                for c in self.criteria
            ]
        lines += ["", f"**Ergebnis: {self.result.value}**"]
        if self.notes:
            lines += ["", "Bemerkungen:", ""]
            lines += [f"- {note}" for note in self.notes]
        lines += ["", "Fotos: (von Hand einfügen)", "", "---", "", ""]
        return "\n".join(lines)


def _cell(value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "ja" if value else "nein"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value).replace("|", "/")


class ProtocolWriter:
    """Appends entries to the Markdown file and to the machine-readable one."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    @property
    def markdown(self) -> Path:
        return self.directory / MARKDOWN_NAME

    @property
    def data(self) -> Path:
        return self.directory / DATA_NAME

    def append(self, entry: Entry) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        if not self.markdown.exists():
            self.markdown.write_text(
                "# Testprotokoll kleX\n\n"
                "Einträge des Protokollprogramms (`python -m klex.protokoll`), neueste "
                "unten. Jeder Eintrag steht auch als Datenzeile in `testprotokoll.jsonl`.\n\n",
                encoding="utf-8",
            )
        with self.markdown.open("a", encoding="utf-8") as file:
            file.write(entry.to_markdown())
        with self.data.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry.to_dict(), ensure_ascii=False) + "\n")


def software_version() -> str:
    """The git commit the software runs from, marked if files were changed."""
    root = Path(__file__).resolve().parents[2]

    def git(*arguments: str) -> str | None:
        try:
            done = subprocess.run(
                ["git", "-C", str(root), *arguments],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return done.stdout.strip() if done.returncode == 0 else None

    commit = git("rev-parse", "--short", "HEAD")
    if commit:
        changed = git("status", "--porcelain", "--untracked-files=no")
        return f"{commit} (mit nicht eingecheckten Änderungen)" if changed else commit
    try:
        return f"klex {metadata.version('klex')} (kein Git-Stand gefunden)"
    except metadata.PackageNotFoundError:
        return "unbekannt"
