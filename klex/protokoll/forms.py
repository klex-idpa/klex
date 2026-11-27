"""Empty protocol forms for the tests without a software part.

T01, T10, T16, T18, T19 and T20 are about wiring, mechanics and liquids. The
runner cannot carry them out; it only hands out a form that says what to do
and what to note, taken from chapter 8 of the Pflichtenheft.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Form:
    id: str
    title: str
    requirements: str
    steps: tuple[str, ...]  # what to do
    record: tuple[str, ...]  # what to note, one line of the table each
    criterion: str

    def to_markdown(self) -> str:
        lines = [
            f"## {self.id} {self.title}",
            "",
            f"- Prüft: {self.requirements}",
            "- Datum und Zeit:",
            "- Softwareversion:",
            "- Durchgeführt von:",
            "- Gerät: Versuchsaufbau / im Gehäuse",
            "",
            "### Durchführung",
            "",
            *(f"{number}. {step}" for number, step in enumerate(self.steps, start=1)),
            "",
            "### Messwerte und Beobachtungen",
            "",
            "| Was | Wert oder Beobachtung |",
            "|---|---|",
            *(f"| {item} | |" for item in self.record),
            "",
            "### Bestehenskriterium",
            "",
            self.criterion,
            "",
            "**Ergebnis:** bestanden / nicht bestanden",
            "",
            "Bemerkungen und Begründung von Abweichungen:",
            "",
            "Fotos: (von Hand einfügen)",
            "",
            "---",
            "",
            "",
        ]
        return "\n".join(lines)


FORMS: dict[str, Form] = {
    form.id: form
    for form in (
        Form(
            "T01",
            "Verkabelung",
            "Verkabelung (Kapitel 4.3)",
            (
                "Alles spannungsfrei. Zwei Personen vergleichen jede Leitung mit dem "
                "Anschlussplan: Polung, Klemmen, Befestigung.",
                "Prüfen: Pumpen an 5 V vom MeanWell-Netzteil, nie vom Pi. PCA9685 VCC an "
                "3,3 V, V+ frei. Gemeinsame Masse von Netzteil, PCA9685 und Pi.",
                "Prüfen: Der Not-Aus trennt mit einem Kontakt die 5 V von Pumpen und "
                "Rührplatte, der zweite Kontakt (Öffner) geht an den GPIO-Eingang.",
                "Einschalten. Versorgungsspannung an einer Pumpe und am Pi messen.",
                "Not-Aus drücken: Spannung an der Pumpe erneut messen.",
            ),
            (
                "Geprüft von (zwei Namen)",
                "Abweichungen vom Anschlussplan",
                "Spannung an der Pumpe (V)",
                "Spannung am Pi, 5-V-Pin (V)",
                "Spannung an der Pumpe bei gedrücktem Not-Aus (V)",
            ),
            "Keine Verdrahtungsfehler; Messwerte innerhalb der Gerätespezifikation "
            "(Pumpe 5 bis 6 V, Pi 4,75 bis 5,25 V).",
        ),
        Form(
            "T10",
            "Bedienbarkeit und Zugänglichkeit",
            "F01, F70 bis F73",
            (
                "Gegenstand (bis etwa 6 x 6 x 6 cm) in die Fotobox legen, Tür schliessen, "
                "wieder entnehmen.",
                "Becher einsetzen und entnehmen. Sitzt er jedes Mal an derselben Stelle?",
                "Jeden Vorratsbehälter nachfüllen.",
                "Wartungsklappen öffnen: Pumpen, Schläuche und Elektronik erreichbar?",
                "Danach Lage von Kamera, Sensor und Dosierkopf mit den Markierungen vergleichen.",
            ),
            (
                "Gegenstand einlegen und entnehmen ohne Demontage (ja / nein)",
                "Tür schirmt das Umgebungslicht ab (ja / nein)",
                "Becherposition eindeutig (ja / nein)",
                "Nachfüllen ohne Demontage (ja / nein)",
                "Wartungszugang (ja / nein)",
                "Kamera, Sensor, Dosierkopf unverändert in Position (ja / nein)",
            ),
            "Alle Vorgänge ohne Demontage möglich; Kamera, Sensor und Dosierkopf "
            "unverändert in Position.",
        ),
        Form(
            "T16",
            "Förderung der Ausgangsflüssigkeiten",
            "Kapitel 5.2",
            (
                "Jede Ausgangsflüssigkeit in der vorgesehenen Verdünnung ansetzen.",
                "Schläuche füllen, Luftblasen entfernen.",
                "Jede Flüssigkeit mit ihrer Pumpe und ihrem Schlauch fördern, zum Beispiel "
                "mit `tools/pumpenbanktest.py --channel <n> --seconds 20`.",
                "Förderverhalten beobachten: Unterbrüche, Blasen, Tropfen nach dem Stopp.",
            ),
            (
                "Cyan 578: Verdünnung, Förderverhalten",
                "Magenta 337: Verdünnung, Förderverhalten",
                "Gelb 205: Verdünnung, Förderverhalten",
                "Schwarz 700: Verdünnung, Förderverhalten",
                "Fünfter Kanal (Wasser oder Weiss 100): Verdünnung, Förderverhalten",
            ),
            "Jede Flüssigkeit lässt sich ohne Förderunterbruch dosieren; die gewählte "
            "Verdünnung ist dokumentiert.",
        ),
        Form(
            "T18",
            "Spülen nach einem Mischdurchlauf",
            "Kapitel 5.5",
            (
                "Einen Mischdurchlauf fahren.",
                "Leitungen gemäss Reinigungsverfahren mit sauberem Wasser spülen. Spülmenge "
                "und Dauer notieren. Reinigungswasser getrennt auffangen.",
                "Gerät erneut betreiben: T03 für einen Kanal und einen Mischdurchlauf "
                "(`.venv/bin/python -m klex.protokoll T03` und `T07`).",
            ),
            (
                "Spülmenge je Kanal (ml)",
                "Dauer (min)",
                "Arbeitsschritte",
                "Verstopfung oder Förderunterbrechung (ja / nein)",
                "Folgedurchlauf: Mengenkriterium erfüllt (Verweis auf den Eintrag T03)",
                "Folgedurchlauf: Farbkriterium erfüllt (Verweis auf den Eintrag T07)",
            ),
            "Keine Verstopfung oder Förderunterbrechung; der Folgedurchlauf erfüllt die "
            "Mengen- und Farbkriterien.",
        ),
        Form(
            "T19",
            "Eingetrocknete Farbreste",
            "Kapitel 5.5",
            (
                "Farbrest in einem separaten Stück des verwendeten Schlauchs antrocknen "
                "lassen (vorläufig 24 Stunden).",
                "Mit lauwarmem Wasser einweichen und spülen.",
                "Durchfluss prüfen.",
            ),
            (
                "Farbe und Verdünnung",
                "Trocknungszeit (h) und Bedingungen",
                "Einweichzeit, Wassertemperatur, Spülmenge",
                "Durchfluss wiederhergestellt (ja / nein)",
                "Verfärbung des Schlauchs (nur Beobachtung)",
            ),
            "Durchfluss wiederhergestellt; Bedingungen und Ergebnis dokumentiert.",
        ),
        Form(
            "T20",
            "Weiss als fünfter Kanal",
            "Kapitel 5.2 (nur falls Weiss eingesetzt wird)",
            (
                "Weiss 100 nach der festgelegten Vorbereitung ansetzen (Verdünnung, Aufrühren).",
                "Förderung prüfen wie bei T16, Dosierung wie bei T03.",
                "Vermischung prüfen wie bei T09.",
                "Standzeit abwarten (vorläufig 24 Stunden), dann Wiederanlauf: erneut dosieren.",
                "Reinigung prüfen wie bei T18.",
            ),
            (
                "Vorbereitung und Verdünnung",
                "Dosierung vor der Standzeit (Verweis auf den Eintrag T03)",
                "Vermischung (Verweis auf den Eintrag T09)",
                "Standzeit (h), Absetzen beobachtet (ja / nein)",
                "Dosierung nach der Standzeit",
                "Reinigung",
            ),
            "Weiss lässt sich nach der festgelegten Vorbereitung gleichmässig dosieren und "
            "erfüllt die Mengen- und Reinigungskriterien.",
        ),
    )
}


def all_forms_markdown() -> str:
    """Every form in one document, as it is kept in ``docs/testformulare.md``."""
    head = (
        "# Testformulare kleX: Tests ohne Softwareteil\n\n"
        "Leere Protokollformulare für T01, T10, T16, T18, T19 und T20 (Pflichtenheft "
        "Kapitel 8). Erzeugt mit `.venv/bin/python -m klex.protokoll formulare`. Die Tests mit "
        "Softwareteil führt `.venv/bin/python -m klex.protokoll <Test>` selbst durch und "
        "protokolliert sie.\n\n"
    )
    return head + "".join(form.to_markdown() for form in FORMS.values())
