"""German texts of the control layer, for status display, dashboard and log."""

from __future__ import annotations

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
