# Testformulare kleX: Tests ohne Softwareteil

Leere Protokollformulare für T01, T10, T16, T18, T19 und T20 (Pflichtenheft Kapitel 8). Erzeugt mit `.venv/bin/python -m klex.protokoll formulare`. Die Tests mit Softwareteil führt `.venv/bin/python -m klex.protokoll <Test>` selbst durch und protokolliert sie.

## T01 Verkabelung

- Prüft: Verkabelung (Kapitel 4.3)
- Datum und Zeit:
- Softwareversion:
- Durchgeführt von:
- Gerät: Versuchsaufbau / im Gehäuse

### Durchführung

1. Alles spannungsfrei. Zwei Personen vergleichen jede Leitung mit dem Anschlussplan: Polung, Klemmen, Befestigung.
2. Prüfen: Pumpen an 5 V vom MeanWell-Netzteil, nie vom Pi. PCA9685 VCC an 3,3 V, V+ frei. Gemeinsame Masse von Netzteil, PCA9685 und Pi.
3. Prüfen: Der Not-Aus trennt mit einem Kontakt die 5 V von Pumpen und Rührplatte, der zweite Kontakt (Öffner) geht an den GPIO-Eingang.
4. Einschalten. Versorgungsspannung an einer Pumpe und am Pi messen.
5. Not-Aus drücken: Spannung an der Pumpe erneut messen.

### Messwerte und Beobachtungen

| Was | Wert oder Beobachtung |
|---|---|
| Geprüft von (zwei Namen) | |
| Abweichungen vom Anschlussplan | |
| Spannung an der Pumpe (V) | |
| Spannung am Pi, 5-V-Pin (V) | |
| Spannung an der Pumpe bei gedrücktem Not-Aus (V) | |

### Bestehenskriterium

Keine Verdrahtungsfehler; Messwerte innerhalb der Gerätespezifikation (Pumpe 5 bis 6 V, Pi 4,75 bis 5,25 V).

**Ergebnis:** bestanden / nicht bestanden

Bemerkungen und Begründung von Abweichungen:

Fotos: (von Hand einfügen)

---

## T10 Bedienbarkeit und Zugänglichkeit

- Prüft: F01, F70 bis F73
- Datum und Zeit:
- Softwareversion:
- Durchgeführt von:
- Gerät: Versuchsaufbau / im Gehäuse

### Durchführung

1. Gegenstand (bis etwa 6 x 6 x 6 cm) in die Fotobox legen, Tür schliessen, wieder entnehmen.
2. Becher einsetzen und entnehmen. Sitzt er jedes Mal an derselben Stelle?
3. Jeden Vorratsbehälter nachfüllen.
4. Wartungsklappen öffnen: Pumpen, Schläuche und Elektronik erreichbar?
5. Danach Lage von Kamera, Sensor und Dosierkopf mit den Markierungen vergleichen.

### Messwerte und Beobachtungen

| Was | Wert oder Beobachtung |
|---|---|
| Gegenstand einlegen und entnehmen ohne Demontage (ja / nein) | |
| Tür schirmt das Umgebungslicht ab (ja / nein) | |
| Becherposition eindeutig (ja / nein) | |
| Nachfüllen ohne Demontage (ja / nein) | |
| Wartungszugang (ja / nein) | |
| Kamera, Sensor, Dosierkopf unverändert in Position (ja / nein) | |

### Bestehenskriterium

Alle Vorgänge ohne Demontage möglich; Kamera, Sensor und Dosierkopf unverändert in Position.

**Ergebnis:** bestanden / nicht bestanden

Bemerkungen und Begründung von Abweichungen:

Fotos: (von Hand einfügen)

---

## T16 Förderung der Ausgangsflüssigkeiten

- Prüft: Kapitel 5.2
- Datum und Zeit:
- Softwareversion:
- Durchgeführt von:
- Gerät: Versuchsaufbau / im Gehäuse

### Durchführung

1. Jede Ausgangsflüssigkeit in der vorgesehenen Verdünnung ansetzen.
2. Schläuche füllen, Luftblasen entfernen.
3. Jede Flüssigkeit mit ihrer Pumpe und ihrem Schlauch fördern, zum Beispiel mit `tools/pumpenbanktest.py --channel <n> --seconds 20`.
4. Förderverhalten beobachten: Unterbrüche, Blasen, Tropfen nach dem Stopp.

### Messwerte und Beobachtungen

| Was | Wert oder Beobachtung |
|---|---|
| Cyan 578: Verdünnung, Förderverhalten | |
| Magenta 337: Verdünnung, Förderverhalten | |
| Gelb 205: Verdünnung, Förderverhalten | |
| Schwarz 700: Verdünnung, Förderverhalten | |
| Fünfter Kanal (Wasser oder Weiss 100): Verdünnung, Förderverhalten | |

### Bestehenskriterium

Jede Flüssigkeit lässt sich ohne Förderunterbruch dosieren; die gewählte Verdünnung ist dokumentiert.

**Ergebnis:** bestanden / nicht bestanden

Bemerkungen und Begründung von Abweichungen:

Fotos: (von Hand einfügen)

---

## T18 Spülen nach einem Mischdurchlauf

- Prüft: Kapitel 5.5
- Datum und Zeit:
- Softwareversion:
- Durchgeführt von:
- Gerät: Versuchsaufbau / im Gehäuse

### Durchführung

1. Einen Mischdurchlauf fahren.
2. Leitungen gemäss Reinigungsverfahren mit sauberem Wasser spülen. Spülmenge und Dauer notieren. Reinigungswasser getrennt auffangen.
3. Gerät erneut betreiben: T03 für einen Kanal und einen Mischdurchlauf (`.venv/bin/python -m klex.protokoll T03` und `T07`).

### Messwerte und Beobachtungen

| Was | Wert oder Beobachtung |
|---|---|
| Spülmenge je Kanal (ml) | |
| Dauer (min) | |
| Arbeitsschritte | |
| Verstopfung oder Förderunterbrechung (ja / nein) | |
| Folgedurchlauf: Mengenkriterium erfüllt (Verweis auf den Eintrag T03) | |
| Folgedurchlauf: Farbkriterium erfüllt (Verweis auf den Eintrag T07) | |

### Bestehenskriterium

Keine Verstopfung oder Förderunterbrechung; der Folgedurchlauf erfüllt die Mengen- und Farbkriterien.

**Ergebnis:** bestanden / nicht bestanden

Bemerkungen und Begründung von Abweichungen:

Fotos: (von Hand einfügen)

---

## T19 Eingetrocknete Farbreste

- Prüft: Kapitel 5.5
- Datum und Zeit:
- Softwareversion:
- Durchgeführt von:
- Gerät: Versuchsaufbau / im Gehäuse

### Durchführung

1. Farbrest in einem separaten Stück des verwendeten Schlauchs antrocknen lassen (vorläufig 24 Stunden).
2. Mit lauwarmem Wasser einweichen und spülen.
3. Durchfluss prüfen.

### Messwerte und Beobachtungen

| Was | Wert oder Beobachtung |
|---|---|
| Farbe und Verdünnung | |
| Trocknungszeit (h) und Bedingungen | |
| Einweichzeit, Wassertemperatur, Spülmenge | |
| Durchfluss wiederhergestellt (ja / nein) | |
| Verfärbung des Schlauchs (nur Beobachtung) | |

### Bestehenskriterium

Durchfluss wiederhergestellt; Bedingungen und Ergebnis dokumentiert.

**Ergebnis:** bestanden / nicht bestanden

Bemerkungen und Begründung von Abweichungen:

Fotos: (von Hand einfügen)

---

## T20 Weiss als fünfter Kanal

- Prüft: Kapitel 5.2 (nur falls Weiss eingesetzt wird)
- Datum und Zeit:
- Softwareversion:
- Durchgeführt von:
- Gerät: Versuchsaufbau / im Gehäuse

### Durchführung

1. Weiss 100 nach der festgelegten Vorbereitung ansetzen (Verdünnung, Aufrühren).
2. Förderung prüfen wie bei T16, Dosierung wie bei T03.
3. Vermischung prüfen wie bei T09.
4. Standzeit abwarten (vorläufig 24 Stunden), dann Wiederanlauf: erneut dosieren.
5. Reinigung prüfen wie bei T18.

### Messwerte und Beobachtungen

| Was | Wert oder Beobachtung |
|---|---|
| Vorbereitung und Verdünnung | |
| Dosierung vor der Standzeit (Verweis auf den Eintrag T03) | |
| Vermischung (Verweis auf den Eintrag T09) | |
| Standzeit (h), Absetzen beobachtet (ja / nein) | |
| Dosierung nach der Standzeit | |
| Reinigung | |

### Bestehenskriterium

Weiss lässt sich nach der festgelegten Vorbereitung gleichmässig dosieren und erfüllt die Mengen- und Reinigungskriterien.

**Ergebnis:** bestanden / nicht bestanden

Bemerkungen und Begründung von Abweichungen:

Fotos: (von Hand einfügen)

---

