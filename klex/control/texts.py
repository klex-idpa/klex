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
}

CONNECTION_LOST = "Verbindung zum Dashboard verloren"
INTERNAL_FAULT = "Interner Fehler der Steuerung"
PUMP_STOPPED = "Pumpenlauf unerwartet beendet"
ESTOP_RELEASED = "Not-Aus entriegelt, Quittierung nötig"
ACKNOWLEDGED = "Quittiert, Gerät wieder im Leerlauf"
RESTART_INTERRUPTED = "Vorgang durch Neustart unterbrochen"
CANCELLED_BEFORE_START = "Vorgang vor dem Start abgebrochen"


def fault_text(fault: Fault) -> str:
    """One short line, for example ``Störung Farbsensor: keine Antwort``."""
    return f"Störung {COMPONENT_TEXT[fault.component]}: {FAULT_KIND_TEXT[fault.kind]}"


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
    "start_sensor_calibration": "Sensorkalibrierung starten",
    "measure_sensor_step": "Kalibrierschritt messen",
    "save_calibration": "Kalibrierung speichern",
    "end_session": "Ablauf beenden",
}
"""German name of every command (key: ``Command`` value), for refusals."""

CALIBRATION_TEXT: dict[str, str] = {"pump": "Pumpen", "camera": "Kamera", "sensor": "Farbsensor"}

MODEL_TEXT: dict[str, str] = {"absorption": "Absorptionsmodell", "neural-net": "neuronales Netz"}

CARD_NOT_USABLE = "Die Referenzkarte ist nicht auswertbar"

# The image processing explains a failed card in English, for the log. These
# are the reasons it knows, by a fragment of that text. A text that matches
# none of them gets no reason in front of the user rather than an English one.
_CARD_REASONS: tuple[tuple[str, str], ...] = (
    (
        "not one flat colour",
        "{patch} ist nicht einfarbig, die Karte liegt nicht am vorgesehenen Ort",
    ),
    ("covers only", "{patch} ist im Bild zu klein"),
    ("usable patches", "zu wenige Farbfelder sind brauchbar, das Bild ist wohl überbelichtet"),
    (
        "mean residual",
        "die Farben passen nicht zur Referenzkarte (falsche oder verdrehte Karte, leere Fotobox)",
    ),
    ("expected a uint8", "das Kamerabild hat ein unerwartetes Format"),
)


def command_refused(command: str, state: str) -> str:
    return f"«{COMMAND_TEXT.get(command, 'Dieser Befehl')}» ist im Zustand {state} nicht möglich."


def card_problem(technical: str) -> str:
    """German sentence for a reference card that could not be evaluated."""
    number = re.search(r"patch (\d+)", technical)
    patch = f"Farbfeld {number.group(1)}" if number else "Ein Farbfeld"
    for fragment, reason in _CARD_REASONS:
        if fragment in technical:
            return f"{CARD_NOT_USABLE}: {reason.format(patch=patch)}."
    return f"{CARD_NOT_USABLE}."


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
