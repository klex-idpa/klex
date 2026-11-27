"""German texts of the control layer, for status display, dashboard and log."""

from __future__ import annotations

import re

from klex.control.state import EndReason
from klex.hal.interfaces import Component, Fault, FaultKind

END_REASON_TEXT: dict[EndReason, str] = {
    EndReason.REACHED: "Zielfarbe erreicht",
    EndReason.MAX_ROUNDS: "Maximale Anzahl Durchgänge erreicht",
    EndReason.MAX_VOLUME: "Maximales Volumen erreicht",
    EndReason.MAX_TIME: "Maximale Gesamtzeit erreicht",
    EndReason.NO_IMPROVEMENT: "Keine Verbesserung durch Zugabe möglich",
    EndReason.UNREACHABLE: "Zielfarbe nicht erreichbar",
    EndReason.USER_ABORT: "Abbruch durch Benutzer",
    EndReason.EMERGENCY_STOP: "Not-Aus betätigt",
    EndReason.FAULT: "Störung",
}

COMPONENT_TEXT: dict[Component, str] = {
    Component.PUMPS: "Pumpen",
    Component.STIRRER: "Rührer",
    Component.SENSOR: "Farbsensor",
    Component.CAMERA: "Kamera",
    Component.DISPLAY: "Statusdisplay",
    Component.ESTOP: "Not-Aus-Eingang",
}

FAULT_KIND_TEXT: dict[FaultKind, str] = {
    FaultKind.MISSING: "keine Antwort",
    FaultKind.TIMEOUT: "Zeitüberschreitung",
    FaultKind.IO: "fehlerhafte Antwort",
    FaultKind.STUCK: "lässt sich nicht abschalten",
}
UNKNOWN_COMPONENT = "unbekannte Komponente"
UNKNOWN_FAULT = "unbekannter Fehler"

# An actuator that cannot be relied on to be off. Only the emergency stop
# helps then, because it cuts the power (F60).
_ACTUATOR_NOT_OFF: dict[Component, str] = {
    Component.PUMPS: "Die Pumpen lassen sich nicht sicher abschalten",
    Component.STIRRER: "Der Rührer lässt sich nicht sicher abschalten",
}
PRESS_ESTOP = "Sofort Not-Aus drücken und gedrückt lassen, bis der Fehler behoben ist"
CUP_UNCERTAIN = "Der Becherinhalt ist unbekannt: Becher verwerfen"


def actuator_alarm(components: tuple[Component, ...]) -> str:
    """What the user must do while an output cannot be switched off."""
    named = ". ".join(_ACTUATOR_NOT_OFF[c] for c in components)
    return f"{named}. {PRESS_ESTOP}."


def acknowledge_refused(components: tuple[Component, ...]) -> str:
    """An actuator that may still be running: the emergency stop is needed."""
    return f"Quittieren ist noch nicht möglich. {actuator_alarm(components)}"


LIST_HAS_NO_GRID = (
    "Die geladene Referenz ist eine Liste einzelner Farbfelder ohne Raster. "
    "Bitte die Kamerakalibrierung mit Einzelfeldern verwenden."
)

CONNECTION_LOST = "Verbindung zum Dashboard verloren"
INTERNAL_FAULT = "Interner Fehler der Steuerung"
PUMP_STOPPED = "Pumpenlauf unerwartet beendet"
ESTOP_RELEASED = "Not-Aus entriegelt, Quittierung nötig"
ACKNOWLEDGED = "Quittiert, Gerät wieder im Leerlauf"
RESTART_INTERRUPTED = "Vorgang durch Neustart unterbrochen"
CANCELLED_BEFORE_START = "Vorgang vor dem Start abgebrochen"


def fault_text(fault: Fault) -> str:
    """One short line, for example ``Störung Farbsensor: keine Antwort``.

    Never raises: this text is built on the way into a safe stop, and a part
    or a kind added to the hardware layer later must not break that path.
    """
    part = COMPONENT_TEXT.get(getattr(fault, "component", None), UNKNOWN_COMPONENT)
    kind = FAULT_KIND_TEXT.get(getattr(fault, "kind", None), UNKNOWN_FAULT)
    return f"Störung {part}: {kind}"


def acknowledge_blocked(fault: Fault) -> str:
    """An actuator that does not take up service again, but is off."""
    return f"Quittieren ist noch nicht möglich: {fault_text(fault)}."


COMMAND_TEXT: dict[str, str] = {
    "capture": "Gegenstand erfassen",
    "select_colour": "Farbe auswählen",
    "set_target": "Zielfarbe eingeben",
    "start_mix": "Mischen starten",
    "abort": "Abbrechen",
    "acknowledge": "Quittieren",
    "reset": "Neuer Vorgang",
    "start_data_capture": "Datenerfassung starten",
    "add_data_point": "Datenpunkt aufnehmen",
    "measure_cup": "Becher erneut messen",
    "confirm_cup_change": "Becherwechsel bestätigen",
    "start_selftest": "Selbsttest starten",
    "retrain_model": "Modell neu erstellen",
    "start_pump_calibration": "Pumpenkalibrierung starten",
    "run_pump_calibration": "Pumpe laufen lassen",
    "enter_pump_amount": "Gemessene Menge eingeben",
    "start_camera_calibration": "Kamerakalibrierung starten",
    "capture_camera_calibration": "Referenzkarte aufnehmen",
    "start_patch_calibration": "Kamerakalibrierung mit Einzelfeldern starten",
    "capture_flat_frame": "Weissbild aufnehmen",
    "skip_flat_frame": "Weissbild überspringen",
    "capture_patch": "Farbfeld aufnehmen",
    "remove_patch": "Farbfeld entfernen",
    "finish_patch_calibration": "Kalibrierung abschliessen",
    "start_sensor_calibration": "Sensorkalibrierung starten",
    "measure_sensor_step": "Kalibrierschritt messen",
    "save_calibration": "Kalibrierung speichern",
    "end_session": "Ablauf beenden",
}
"""German name of every command (key: ``Command`` value), for refusals."""

CALIBRATION_TEXT: dict[str, str] = {"pump": "Pumpen", "camera": "Kamera", "sensor": "Farbsensor"}

MODEL_TEXT: dict[str, str] = {"absorption": "Absorptionsmodell", "neural-net": "neuronales Netz"}

CARD_NOT_USABLE = "Die Referenzkarte ist nicht auswertbar"
PATCH_NOT_USABLE = "Das Farbfeld ist nicht auswertbar"
FLAT_NOT_USABLE = "Das Weissbild ist nicht brauchbar"
FIT_NOT_POSSIBLE = "Die Kalibrierung lässt sich nicht berechnen"

# German reason for every ``CalibrationError.reason`` of the image processing,
# once for each thing the user was doing: a grid card in one frame, a single
# patch, the flat frame of the empty box, the final fit over single patches.
# ``{patch}`` is "Farbfeld 3" when the error names a patch.
_CALIBRATION_REASONS: dict[str, dict[str, str]] = {
    "card": {
        "not_flat": "{patch} ist nicht einfarbig, die Karte liegt nicht am vorgesehenen Ort",
        "too_small": "{patch} ist im Bild zu klein",
        "too_few_patches": (
            "zu wenige Farbfelder sind brauchbar (überbelichtet oder farblich zu ähnlich)"
        ),
        "residual_too_high": (
            "die Farben passen nicht zur Referenzkarte "
            "(falsche oder verdrehte Karte, leere Fotobox)"
        ),
        "bad_frame": "das Kamerabild hat ein unerwartetes Format",
        "no_layout": (
            "die geladene Referenz ist eine Liste einzelner Farbfelder ohne Raster, "
            "bitte die Kamerakalibrierung mit Einzelfeldern verwenden"
        ),
    },
    "patch": {
        "not_flat": "es ist im Bild nicht einfarbig und bedeckt den Messort nicht ganz",
        "too_small": "der Messort ist im Bild zu klein",
        "bad_frame": "das Kamerabild hat ein unerwartetes Format",
    },
    "flat": {
        "not_flat": "die Fotobox ist nicht leer oder ungleichmässig beleuchtet",
        "too_small": "das Bild ist zu klein",
        "bad_frame": "das Bild ist überbelichtet oder hat ein unerwartetes Format",
    },
    "fit": {
        "too_few_patches": (
            "zu wenige brauchbare Farbfelder, oder ihre Farben liegen zu nah beieinander"
        ),
        "residual_too_high": (
            "die Aufnahmen passen nicht zu den Sollwerten "
            "(falsches Farbfeld aufgelegt oder falsche Sollwerte)"
        ),
    },
}
_CALIBRATION_SUBJECT = {
    "card": CARD_NOT_USABLE,
    "patch": PATCH_NOT_USABLE,
    "flat": FLAT_NOT_USABLE,
    "fit": FIT_NOT_POSSIBLE,
}

# Only for callers that have nothing but the English text of the image
# processing: the reason found by a fragment of that text.
_REASON_FRAGMENTS: tuple[tuple[str, str], ...] = (
    ("not one flat colour", "not_flat"),
    ("covers only", "too_small"),
    ("usable patches", "too_few_patches"),
    ("mean residual", "residual_too_high"),
    ("expected a uint8", "bad_frame"),
)


def command_refused(command: str, state: str) -> str:
    return f"«{COMMAND_TEXT.get(command, 'Dieser Befehl')}» ist im Zustand {state} nicht möglich."


def calibration_problem(error: object, subject: str = "card") -> str:
    """German sentence for a camera calibration step that failed.

    ``error`` is the exception of the image processing. Its ``reason`` and
    ``patch`` attributes decide the wording. ``subject`` says what the user was
    doing: ``card``, ``patch``, ``flat`` or ``fit``. An error without a known
    reason gets the plain sentence, never the English text.
    """
    reason = getattr(error, "reason", None)
    number = getattr(error, "patch", None)
    if reason is None:
        technical = str(error)
        reason = next((r for fragment, r in _REASON_FRAGMENTS if fragment in technical), None)
        found = re.search(r"patch (\d+)", technical)
        number = int(found.group(1)) if found else None
    patch = f"Farbfeld {number}" if number else "Ein Farbfeld"
    sentence = _CALIBRATION_REASONS[subject].get(reason)
    if sentence is None:
        return f"{_CALIBRATION_SUBJECT[subject]}."
    return f"{_CALIBRATION_SUBJECT[subject]}: {sentence.format(patch=patch)}."


def card_problem(error: object) -> str:
    """German sentence for a reference card that could not be evaluated."""
    return calibration_problem(error, "card")


def too_few_points(needed: int, present: int) -> str:
    return (
        "Das Modell wurde nicht neu erstellt: zu wenig Datenpunkte "
        f"(mindestens {needed} nötig, vorhanden {present})."
    )


MODEL_NOT_FITTED = (
    "Das Modell wurde nicht neu erstellt: Aus den Datenpunkten liess sich kein Modell anpassen."
)


def model_fitted(variant: str, mean_delta_e: float) -> str:
    name = MODEL_TEXT.get(variant, variant)
    return f"Modell neu erstellt: {name}, mittleres Delta E {mean_delta_e:.1f} auf den Prüfdaten"
