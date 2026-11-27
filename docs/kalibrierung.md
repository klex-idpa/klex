# Kalibrierung: Schritt für Schritt am Gerät

Diese Anleitung führt durch die erste Kalibrierung von kleX und durch jede spätere: Pumpen, Kamera, Farbsensor, Datenerfassung, Mischmodell. Sie setzt voraus, dass die Software installiert ist und jede Komponente einzeln geprüft wurde (`docs/installation.md`, Abschnitte 1 bis 5).

Zeitbedarf für alles zusammen: etwa drei Stunden. Pumpen 45 Minuten, Kamera 10 Minuten, Sensor 30 Minuten, Datenerfassung 60 Minuten, Modell und Prüfung 30 Minuten.

## Übersicht und Reihenfolge

Die Schritte bauen aufeinander auf. Die Reihenfolge ist verbindlich.

| Schritt | Was | Ergebnis | Braucht |
|---|---|---|---|
| 0 | Vorbereitung | Gerät steht fest, Einstellungen passen | |
| 1 | Pumpen, jeder Kanal einzeln | Fördermenge und Nachlauf je Kanal | Flüssigkeiten in der endgültigen Verdünnung |
| 2 | Kamera | Korrektur Kamera nach CIELAB | Referenzfarbkarte |
| 3 | Farbsensor | Dunkelwert, Weisswert, Korrektur Sensor nach CIELAB | Referenzfarbkarte, weisser Untergrund |
| 4 | Datenerfassung | etwa 50 Datenpunkte in 10 Bechern | Schritte 1 und 3 |
| 5 | Mischmodell erstellen | Modell für die Rezepte, Vergleich der zwei Varianten | Schritt 4 |
| 6 | Prüfen | Einträge im Testprotokoll | Schritte 1 bis 5 |

**Wann neu kalibrieren?**

| Änderung | Neu zu machen |
|---|---|
| Schlauch, Pumpe, Flüssigkeit oder Verdünnung eines Kanals geändert | Schritt 1 für diesen Kanal, danach 4 und 5 |
| Kamera, Beleuchtung der Fotobox oder Kameraeinstellungen geändert | Schritt 2 |
| Sensor, seine Beleuchtung, seine Lage, Bechertyp, Untergrund oder Sensoreinstellungen geändert | Schritte 3, 4 und 5 (alte Datenpunkte gelten nicht mehr) |
| Drehknopf des Rührers verstellt, Rührzeiten geändert | T09 wiederholen, bei Abweichung 4 und 5 |
| Einbau ins Gehäuse | alles (Q02, Q03) |

Jede Kalibrierung wird mit Datum gespeichert. Die neueste gilt, die älteren bleiben in der Datenbank.

## 0. Vorbereitung

1. **Gerät fertig aufbauen.** Kamera, Beleuchtung, Sensor und Becherposition dürfen nach der Kalibrierung nicht mehr verschoben werden.
2. **Flüssigkeiten ansetzen**, in der Verdünnung, die im Betrieb gilt. Produkt, Farbnummer und Verdünnung notieren. Für die Datenerfassung werden rund 80 ml Cyan, 110 ml Magenta, 130 ml Gelb, 115 ml Schwarz und 390 ml Wasser gefördert; mit Reserve je 250 ml Farbe und 1 l Wasser bereitstellen.
3. **Schläuche füllen**, bis an jedem Auslass Flüssigkeit austritt, Luftblasen entfernen. Den Vorlauf verwerfen.
4. **Herstellerwerte der Referenzkarte** als `data/referenzkarte.json` auf den Pi legen. Ohne diese Datei rechnet die Software mit den Nennwerten des ColorChecker Classic. Format:

   ```json
   {"name": "Karte XY, Seriennummer", "rows": 4, "columns": 6,
    "patches": [{"name": "dark skin", "lab": [37.5, 14.4, 14.9]}, "..."]}
   ```

   Felder zeilenweise von links oben. Die Werte müssen für D65 gelten; Werte für D50 zuerst umrechnen (`klex.color.adapt_d50_to_d65`).
5. **Sensor und Kamera einstellen**, bevor kalibriert wird (Dienst dafür anhalten: `sudo systemctl stop klex`, danach wieder starten):
   - `.venv/bin/python tools/sensortest.py` über dem weissen Untergrund: Der hellste Kanal soll zwischen 50 und 90 % des Vollausschlags liegen. Sonst `sensor.gain` oder `sensor.led_current_ma` in `data/klex.toml` anpassen.
   - `.venv/bin/python tools/kameratest.py` mit der Karte in der Fotobox: Das weisse Feld darf in keinem Kanal über etwa 240 liegen, das Bild muss scharf sein. Sonst `camera.exposure_us`, `camera.colour_gains`, `camera.lens_position` anpassen.

   Jede spätere Änderung an diesen Werten macht die Schritte 2 und 3 ungültig.
6. **Rührer einstellen (noch zu bestätigen, das Bauteil ist noch nicht da).** Vorgesehen ist ein gekaufter Magnetrührer für 5 V mit Drehknopf, den ein Relais schaltet. Den Drehknopf einmal so einstellen, dass der Rührfisch bei 50 ml und bei 100 ml sicher mitläuft und nichts spritzt. Stellung markieren und danach nicht mehr anfassen. Mit `.venv/bin/python tools/ruehrertest.py` messen, wie lange der Rührer bis zur vollen Drehzahl braucht und wie lange er nach dem Abschalten ausläuft. Daraus die Zeiten in `data/klex.toml` setzen: `stirring.stir_time_s` = Anlaufzeit plus Mischzeit, `stirring.settle_time_s` = Auslaufzeit plus Beruhigung der Oberfläche. Die Standardwerte (10 s und 3 s) sind Annahmen.

7. **Beleuchtung der Fotobox prüfen.** Die Software schaltet und prüft sie nicht; sie nimmt an, dass das Licht mit der Versorgung an ist. Die Kamerakalibrierung gilt nur, solange dieses Licht gleich bleibt (Q02). Ein ausgeschaltetes oder schwächeres Licht zeigt sich nur als dunkle Bilder und falsche Farben, nicht als Störung.

Alle Kalibrierungen laufen im Dashboard (`http://10.42.0.1`) in der Ansicht **Kalibrierung**, die Datenerfassung und das Mischmodell in der Ansicht **Betriebsarten**. Das Gerät muss dafür im Leerlauf sein. Die Ansicht Kalibrierung zeigt zu jeder Kalibrierung das Datum und die Güte (Fördermenge und Nachlauf je Pumpe, Restfehler von Kamera und Sensor).

Befehle in dieser Anleitung, die mit `.venv/bin/python` beginnen, laufen am Pi im Ordner `klex` (über SSH). Am Entwicklungsrechner heisst derselbe Befehl `uv run python ...`.

## 1. Pumpen kalibrieren (F31, F53)

Für jeden der fünf Kanäle einzeln, mit der Flüssigkeit, die er im Betrieb fördert. Gebraucht wird ein Messzylinder (50 ml, Teilung 1 ml oder feiner) oder eine Waage mit 0,1 g Auflösung. Mit der Waage: Gewicht durch die Dichte der Flüssigkeit teilen; für die verdünnten Farben reicht 1,00 g/ml, bis die Dichte bestimmt ist.

1. Im Abschnitt **Pumpen** in der Zeile der Pumpe auf «Kalibrieren».
2. Leeren, trockenen Messzylinder unter den Dosierkopf stellen.
3. «Pumpe 20 Sekunden laufen lassen». Die Software gibt die Laufzeit vor: abwechselnd **20 s** und **5 s**. Erst zwei verschiedene Laufzeiten trennen Fördermenge und Nachlauf.
4. Warten, bis nichts mehr nachtropft (etwa 5 Sekunden). Menge ablesen, bei «Gemessene Menge in ml» eingeben, «Menge übernehmen».
5. Schritte 2 bis 4 wiederholen, bis **mindestens vier Läufe** eingetragen sind (zwei lange, zwei kurze). Besser sechs.
6. Die Software zeigt nach jeder Eingabe die Fördermenge in ml/s und den Nachlauf in ml, berechnet aus allen Läufen. Springen die Werte zwischen zwei Eingaben stark, einen weiteren Lauf machen.
7. «Kalibrierung speichern». Nächste Pumpe.

Was zu erwarten ist: Fördermenge um 1,2 ml/s (die Pumpe schafft laut Hersteller 85 ml/min bei voller Drehzahl an 6 V, an 5 V etwas weniger), Nachlauf wenige Zehntel ml. Zwei Kanäle können sich um 10 % unterscheiden; darum wird jeder einzeln kalibriert.

| Beobachtung | Ursache und Abhilfe |
|---|---|
| Menge schwankt von Lauf zu Lauf um mehr als 3 % | Luft im Schlauch, Schlauch nicht ganz gefüllt, Vorratsbehälter fast leer |
| Nachlauf wird als 0 angezeigt | normal, wenn er kleiner ist als die Streuung; mehr Läufe machen |
| Pumpe fördert rückwärts | `wiring.pump_run_pulse_us` für diesen Kanal auf 2500 |
| Pumpe kriecht nach dem Stopp | `wiring.pump_stop_trim_us` für diesen Kanal |

«Beenden ohne Speichern» lässt die bisherige Kalibrierung unverändert.

**Prüfung (T03):** Dienst anhalten, dann `.venv/bin/python -m klex.protokoll T03 --wer "Name"`. Das Programm dosiert pro Kanal fünfmal 20 ml, fragt jedes Mal nach der abgelesenen Menge und schreibt den Eintrag fürs Testprotokoll. Bestanden, wenn jede Ausgabe innerhalb ±5 % liegt.

## 2. Kamera kalibrieren (F11, F53)

1. Im Abschnitt **Kamera** auf «Kamera kalibrieren».
2. Referenzfarbkarte in die Fotobox legen. Sie muss an dem Ort liegen, den `vision.card_region` beschreibt (Standard: Die Karte füllt das ganze Bild; sonst die vier Anteile links, oben, rechts, unten in `data/klex.toml` eintragen). Es gibt keine automatische Kartenerkennung. Tür schliessen.
3. «Referenzkarte aufnehmen». Die Software berechnet die Korrektur und zeigt den **Restfehler** in Delta E (die mittlere Abweichung auf den Feldern der Karte).
4. Ist der Restfehler klein, «Kalibrierung speichern». Sonst die Lage der Karte korrigieren und «Erneut aufnehmen».

Was zu erwarten ist: im Simulator Delta E um 0,5. Am Gerät sind Werte bis etwa 2 gut. Über 5 lehnt die Software die Kalibrierung ab.

Gelingt es nicht, meldet das Gerät «Die Referenzkarte ist nicht auswertbar» mit dem Grund:

| Grund in der Meldung | Abhilfe |
|---|---|
| Farbfeld N ist nicht einfarbig, die Karte liegt nicht am vorgesehenen Ort | Karte liegt schief oder nicht am eingestellten Ort (`vision.card_region`) |
| Farbfeld N ist im Bild zu klein | `vision.card_region` stimmt nicht |
| zu wenige Farbfelder sind brauchbar, das Bild ist wohl überbelichtet | Belichtung senken (Abschnitt 0, Punkt 5) |
| die Farben passen nicht zur Referenzkarte (falsche oder verdrehte Karte, leere Fotobox) | Karte und ihre Lage prüfen, Tür schliessen, Beleuchtung der Fotobox prüfen, `referenzkarte.json` prüfen |

**Prüfung (T04):** `.venv/bin/python -m klex.protokoll T04 --wer "Name"`, Karte in der Fotobox lassen. Sechs Felder werden je fünfmal aufgenommen. Bestanden, wenn kein Feld um mehr als Delta E 3 streut.

## 3. Farbsensor kalibrieren (F41, F53)

Gebraucht werden der weisse Untergrund (leerer Becher an der Becherposition) und die Felder der Referenzkarte. Jedes Feld muss an die **Messposition**, also dorthin, wo sonst die Oberfläche der Flüssigkeit beziehungsweise der Becherboden ist, in gleichem Abstand und gleicher Lage. Wie die Felder dorthin kommen (Karte zerschneiden oder eine Halterung, die die Karte verschiebt), legt die Konstruktion fest und wird hier ergänzt, sobald es feststeht. Die Messgeometrie ist Teil der Kalibrierung: Abstand, Lage und Abschirmung mit einem Foto dokumentieren.

1. Im Abschnitt **Farbsensor** auf «Sensor kalibrieren».
2. **Dunkelwert:** Klappe schliessen, «Dunkelwert messen». Die Software schaltet die Beleuchtung des Sensors dafür aus.
3. **Weisswert:** leeren Becher auf den weissen Untergrund stellen, «Weisswert messen».
4. **Farbfelder:** Die Software nennt das nächste Feld mit Namen. Feld an die Messposition legen, «Feld messen». Feld um Feld, bis alle gemessen sind. Gemessene Felder tragen in der Übersicht einen Punkt; ein Feld antippen misst es neu, wenn es verrutscht war.
5. «Kalibrierung speichern» ist ab drei Feldern möglich. **Alle 24 Felder messen:** Mit wenigen Feldern stimmt die Farbskala nur ungefähr.

Meldet der Sensor eine Störung «saturated», ist er übersteuert: `sensor.gain` oder `sensor.led_current_ma` senken und Schritt 3 neu beginnen.

**Prüfung (T05):** `.venv/bin/python -m klex.protokoll T05 --wer "Name"`. Das Programm mischt 50 ml und misst dieselbe Mischung zehnmal ohne und zehnmal mit Herausnehmen und Wiedereinsetzen des Bechers. Bestanden, wenn die Messungen um weniger als Delta E 2 streuen. Dieser Test ist die Voraussetzung dafür, den Grenzwert der Mischung (Delta E 5, vorläufig) verbindlich festzulegen.

## 4. Datenerfassung (F51)

Das Mischmodell entsteht aus Messungen des Geräts selbst. In der Datenerfassung dosiert das Gerät vorgegebene Zugaben in einen Becher, rührt, misst und speichert nach **jeder** Zugabe einen Datenpunkt mit dem gesamten Becherinhalt. Mehrere Datenpunkte entstehen so kumulativ in einem Becher.

1. Ansicht Betriebsarten, «Datenerfassung starten» (ein Name für die Messreihe ist freiwillig). Ohne das Häkchen «Zufällige Zugaben statt Erfassungsplan» folgt sie dem **Erfassungsplan**: 10 Becher mit je 5 Zugaben.
2. Leeren Becher einsetzen.
3. «Nächste Zugabe des Plans dosieren». Das Gerät dosiert, rührt, misst. Das dauert je nach Menge 20 bis 60 Sekunden.
4. Wiederholen, bis das Gerät den **Becherwechsel** verlangt («Dieser Becher ist fertig», nach fünf Zugaben). Becher leeren oder einen frischen einsetzen, «Becher gewechselt».
5. Nach dem zehnten Becher «Datenerfassung beenden». Sie kann jederzeit beendet und später fortgesetzt werden; die gespeicherten Punkte bleiben.

Warum der Plan so aussieht:

- Die ersten vier Becher beginnen mit je **einer** Farbe in viel Wasser, damit das Modell jede Farbe allein sieht.
- Die Becher werden **verschieden voll** (60 bis 100 ml), und einzelne Zugaben sind **nur Wasser**. Nur daran lässt sich erkennen, ob Wasser die gemessene Farbe aufhellt oder nicht. Davon hängt ab, wie das Modell rechnet.

Hinweise:

- Becher zwischen zwei Bechern des Plans ganz leeren und ausspülen: Ein Rest verfälscht alle Punkte dieses Bechers.
- Eigene Zugaben sind möglich («Oder Mengen in ml vorgeben», dann «Diese Zugabe dosieren»), zum Beispiel für die Mischproben von Niklas. Sie werden als `manual` gespeichert. «Nur messen» misst den Becher erneut, ohne etwas zuzugeben und ohne einen Datenpunkt zu speichern. Auch die zufällige Erfassung ist möglich; der Plan ist für das erste Modell die bessere Wahl.
- Mehr Datenpunkte schaden nicht. Nach dem zehnten Becher beginnt bei einer neuen Datenerfassung ein neuer Plan mit anderen Mischungen.
- Auch jeder Durchgang eines normalen Mischvorgangs wird als Datenpunkt gespeichert. Das Modell wird also mit jedem Betrieb besser, sobald es neu erstellt wird.

## 5. Mischmodell erstellen und den Vergleich lesen (F20, F24, T06)

Ansicht Betriebsarten, Abschnitt **Mischmodell**, «Modell neu erstellen» (nur im Leerlauf), oder am Pi:

```bash
.venv/bin/python -m klex.color.training --nur-datenpunkte
```

Nötig sind mindestens 10 Datenpunkte, sinnvoll sind die 50 des Plans. Das Training dauert am Entwicklungsrechner wenige Sekunden; auf dem Pi ist es noch nicht gemessen. Danach gilt das neue Modell sofort. Der Befehl am Pi wirkt erst nach `sudo systemctl restart klex`.

Die Software teilt die Datenpunkte auf: 80 % zum Trainieren, 20 % zum Prüfen (ganze Becher bleiben zusammen). Sie passt beide Varianten an und nimmt die mit dem kleineren mittleren Delta E auf den Prüfdaten in Betrieb. Der Vergleich steht danach im Dashboard im Abschnitt Mischmodell und in `data/exports/modellvergleich.md`:

```
| Variante                   | Training Mittel | Training Maximum | Prüfung Mittel | Prüfung Maximum |
| Lineares Absorptionsmodell | 0.13            | 0.36             | 0.26           | 0.49            |
| Neuronales Netz            | 0.14            | 0.41             | 2.53           | 7.56            |
```

(Die Zahlen stammen aus dem Simulator mit 50 Datenpunkten, Optik `path`. Das Netz trifft hier die Trainingspunkte gleich gut, die Prüfpunkte aber zehnmal schlechter: Es hat auswendig gelernt.) So liest man ihn:

- **Prüfung Mittel** ist die Zahl, die zählt: So weit liegt die Vorhersage im Mittel neben einer Messung, die das Modell nie gesehen hat. Sie sollte deutlich unter dem Grenzwert der Mischung (Delta E 5) liegen, sonst braucht fast jede Farbe Korrekturen.
- Ist **Training** viel kleiner als **Prüfung**, hat das Modell die Punkte auswendig gelernt: mehr Datenpunkte erfassen.
- **Prüfung Maximum** zeigt den schlechtesten Fall. Ein einzelner hoher Wert ist oft ein verdorbener Datenpunkt (Becher nicht geleert, Luft im Schlauch).
- Unter der Tabelle steht, welches **Verhalten** das Absorptionsmodell gewählt hat: «Anteile (Wasser hellt auf)», «Menge im Lichtweg (Wasser hellt nicht auf)» oder beides. Das ist ein Ergebnis über den echten Becher und gehört ins Projektjournal.
- Die letzte Zeile nennt die Variante, die im Betrieb verwendet wird.

**Prüfung (T06):** `.venv/bin/python -m klex.protokoll T06 --wer "Name"` schreibt denselben Vergleich als Eintrag ins Testprotokoll, ohne das Modell im Betrieb zu ändern.

## 6. Prüfen und protokollieren

Mit den Kalibrierungen und dem Modell lassen sich die Tests aus Kapitel 8 durchführen. Auf dem Pi zuerst den Dienst anhalten (`sudo systemctl stop klex`), am Ende wieder starten.

| Befehl | Test | Dauer am Gerät etwa |
|---|---|---|
| `.venv/bin/python -m klex.protokoll T07` | fünf Referenzfarben mischen | 15 min |
| `.venv/bin/python -m klex.protokoll T08` | nicht erreichbare Farbe, Abbruchgrenzen | 10 min |
| `.venv/bin/python -m klex.protokoll T09` | Vermischung: Messung vor und nach zusätzlichem Rühren | 10 min |
| `.venv/bin/python -m klex.protokoll T17` | drei Rezepte je dreimal | 20 min |
| `.venv/bin/python -m klex.protokoll T13` | Dashboard im WLAN, Zustandswechsel, Statusdisplay | 10 min |
| `.venv/bin/python -m klex.protokoll alle` | alle Tests mit Softwareteil | 2 h |

Das Programm sagt bei jedem Schritt, was zu tun ist (Becher wechseln, Menge ablesen, Not-Aus drücken) und wartet. Die Einträge liegen danach in `data/protokoll/testprotokoll.md`; Fotos von Hand ergänzen. Den Ordner `data/protokoll/` nach jeder Sitzung von Hand auf den Laptop kopieren (`scp -r <Benutzer>@10.42.0.1:klex/data/protokoll ./`): Die tägliche Sicherung des Pi enthält ihn nicht. Die Formulare für die Tests ohne Softwareteil stehen in `docs/testformulare.md`.

Die Rezepte von T09 und T17 und die Mischung von T05 sind in `protokoll.repeat_recipes` festgelegt (drei Rezepte zu 50 ml). Sobald das Team eigene Rezepte gewählt hat, dort eintragen.

## Sichern

Nach einer Kalibriersitzung die Daten sichern (`./deploy/backup.sh`, siehe `docs/installation.md`) und das Archiv in den Projektordner legen. Kalibrierungen, Datenpunkte und Modell liegen in `data/klex.sqlite3` und `data/models/`.
