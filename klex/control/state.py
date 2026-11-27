"""Names shared by the control layer, the database and the dashboard.

The state machine itself is ``klex.control.machine``.
"""

from __future__ import annotations

from enum import StrEnum


class State(StrEnum):
    """The fixed states of F03. The values are the German names shown to the user."""

    IDLE = "Leerlauf"
    CAPTURE = "Erfassen"
    SELECT = "Auswahl"
    RECIPE = "Rezept"
    DOSE = "Dosieren"
    STIR = "Rühren"
    MEASURE = "Messen"
    EVALUATE = "Bewerten"
    CORRECT = "Korrigieren"
    DONE = "Fertig"
    ABORT = "Abbruch"


class EndReason(StrEnum):
    """Why a run ended (F22, F42, F44, F05, F61, F63). Stored in the database;

    the dashboard translates the keys into German text.
    """

    REACHED = "reached"  # Delta E below the limit (F42)
    MAX_ROUNDS = "max_rounds"  # F44
    MAX_VOLUME = "max_volume"  # F44
    MAX_TIME = "max_time"  # F44
    NO_IMPROVEMENT = "no_improvement"  # F44: only removing liquid would help
    UNREACHABLE = "unreachable"  # F22: rejected before the start
    USER_ABORT = "user_abort"  # F05
    EMERGENCY_STOP = "emergency_stop"  # F61
    FAULT = "fault"  # F63
