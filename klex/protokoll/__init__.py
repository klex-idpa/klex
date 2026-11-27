"""Test protocol runner (chapter 8): carries out the tests with a software part

and writes one protocol entry per run. Command: ``python -m klex.protokoll``.
"""

from klex.protokoll.bench import Bench, NotRunnable
from klex.protokoll.checks import CHECKS, Check
from klex.protokoll.entry import Criterion, Entry, ProtocolWriter, Result
from klex.protokoll.forms import FORMS, Form
from klex.protokoll.person import ConsolePerson, Person, SimPerson
from klex.protokoll.runner import open_bench, run_check

__all__ = [
    "CHECKS",
    "FORMS",
    "Bench",
    "Check",
    "ConsolePerson",
    "Criterion",
    "Entry",
    "Form",
    "NotRunnable",
    "Person",
    "ProtocolWriter",
    "Result",
    "SimPerson",
    "open_bench",
    "run_check",
]
