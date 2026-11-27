# Kalibrierung: Schritt für Schritt am Gerät

Diese Anleitung führt durch die erste Kalibrierung von kleX und durch jede spätere: Pumpen, Kamera, Farbsensor, Datenerfassung, Mischmodell. Sie setzt voraus, dass die Software installiert ist und jede Komponente einzeln geprüft wurde (`docs/installation.md`, Abschnitte 1 bis 5).

Zeitbedarf für alles zusammen: etwa drei Stunden. Pumpen 45 Minuten, Kamera 30 Minuten (Farbfächer mit 24 Feldern), Sensor 30 Minuten, Datenerfassung 60 Minuten, Modell und Prüfung 30 Minuten.

## Übersicht und Reihenfolge

Die Schritte bauen aufeinander auf. Die Reihenfolge ist verbindlich.

| Schritt | Was | Ergebnis | Braucht |
|---|---|---|---|
| 0 | Vorbereitung | Gerät steht fest, Einstellungen passen | |
| 1 | Pumpen, jeder Kanal einzeln | Fördermenge und Nachlauf je Kanal | Flüssigkeiten in der endgültigen Verdünnung |
| 2 | Kamera, Farbfeld um Farbfeld des Farbfächers | Korrektur Kamera nach CIELAB | Farbfächer, leere Fotobox für das Weissbild |
| 3 | Farbsensor, derselbe Fächer ein zweites Mal | Dunkelwert, Weisswert, Korrektur Sensor nach CIELAB | Farbfächer, weisser Untergrund |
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
4. **Sollwerte des Farbfächers** als `data/referenzkarte.json` auf den Pi legen (Abschnitt «Die Referenz: der Farbfächer» unten). Ohne diese Datei rechnet die Software mit den Nennwerten einer Karte, die das Team nicht hat (ColorChecker Classic): Die Kalibrierung wäre wertlos.
5. **Sensor und Kamera einstellen**, bevor kalibriert wird (Dienst dafür anhalten: `sudo systemctl stop klex`, danach wieder starten):
   - `.venv/bin/python tools/sensortest.py` über dem weissen Untergrund: Der hellste Kanal soll zwischen 50 und 90 % des Vollausschlags liegen. Sonst `sensor.gain` oder `sensor.led_current_ma` in `data/klex.toml` anpassen.
   - `.venv/bin/python tools/kameratest.py` mit dem hellsten Farbfeld des Fächers (Weiss) am Messort in der Fotobox: Es darf in keinem Kanal über etwa 240 liegen, das Bild muss scharf sein. Sonst `camera.exposure_us`, `camera.colour_gains`, `camera.lens_position` anpassen. Das gespeicherte Bild (`kameratest.png`) wird in Abschnitt 2 noch einmal gebraucht, um den Messort einzustellen.

   Jede spätere Änderung an diesen Werten macht die Schritte 2 und 3 ungültig.
6. **Rührer einstellen (noch zu bestätigen, das Bauteil ist noch nicht da).** Gewählt ist der Mini-Magnetrührer MIN-1 (5 V, mit Drehknopf) mit einem PTFE-Rührfisch 6 x 30 mm, den ein Relaismodul schaltet. Immer denselben Rührfisch verwenden. Den Drehknopf einmal so einstellen, dass der Rührfisch bei 50 ml und bei 100 ml sicher mitläuft und nichts spritzt. Stellung markieren und danach nicht mehr anfassen. Mit `.venv/bin/python tools/ruehrertest.py` messen, wie lange der Rührer bis zur vollen Drehzahl braucht und wie lange er nach dem Abschalten ausläuft. Daraus die Zeiten in `data/klex.toml` setzen: `stirring.stir_time_s` = Anlaufzeit plus Mischzeit, `stirring.settle_time_s` = Auslaufzeit plus Beruhigung der Oberfläche. Die Standardwerte (10 s und 3 s) sind Annahmen.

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

## Die Referenz: der Farbfächer

Kamera und Sensor werden gegen dieselbe Referenz kalibriert und messen danach auf derselben Farbskala (F11, F41). Die Referenz des Teams ist ein RAL-Farbfächer für Maler mit einzelnen Farbstreifen, keine Karte mit Raster. Jeder Streifen wird einzeln aufgenommen, zuerst alle in der Fotobox (Kamera), dann alle noch einmal an der Messposition des Sensors.

> **Noch offen, hier nachtragen, sobald es feststeht:**
> - Produkt des Fächers (Hersteller, Bezeichnung, Ausgabe, glänzend oder matt): ______________________
> - Quelle der CIELAB-Werte (Tabelle des Herstellers mit Lichtart und Beobachter, oder eigene Messung mit welchem Gerät): ______________________
>
> In dieser Anleitung und im Repository stehen absichtlich **keine** RAL-Werte. Sie kommen aus der Quelle, die das Team hier einträgt.

**Welche Streifen.** Mindestens 7 brauchbare Farbfelder sind nötig, 20 bis 24 sind empfohlen. Sie sollen den Farbraum abdecken:

- Weiss, drei bis vier Grautöne von hell bis dunkel, Schwarz
- kräftige Töne rund um den Farbkreis: Gelb, Orange, Rot, Violett, Blau, Türkis, Grün
- einige helle und einige dunkle, gedeckte Töne (Beige, Braun, Oliv, Pastelltöne)
- keine Leuchtfarben und keine Metallic- oder Perlglanztöne: Ihre Farbe hängt vom Blickwinkel ab

Nur Grautöne oder nur ähnliche Farben genügen nicht, auch wenn es sieben sind: Die Software lehnt das ab («Farben zu ähnlich»).

**Die Datei `data/referenzkarte.json`.** Eine Liste benannter Farbfelder mit ihrem Sollwert in CIELAB. Für einen Fächer steht `rows` auf 1 und `columns` auf der Anzahl der Felder:

```json
{
  "name": "RAL-Fächer der Schule (Produkt und Ausgabe hier eintragen)",
  "rows": 1,
  "columns": 3,
  "illuminant": "D65",
  "observer": "10",
  "patches": [
    {"name": "RAL 0000 Beispiel Weiss", "lab": [95.0, 0.0, 2.0]},
    {"name": "RAL 0000 Beispiel Grau",  "lab": [55.0, 0.0, 0.0]},
    {"name": "RAL 0000 Beispiel Rot",   "lab": [40.0, 50.0, 30.0]}
  ]
}
```

Die drei Einträge zeigen nur die Form. Die Zahlen sind **Beispielzahlen, keine RAL-Werte**, und «RAL 0000» gibt es nicht.

| Angabe | Bedeutung |
|---|---|
| `name` | Name der Referenz. Er wird mit jeder Kamerakalibrierung gespeichert und steht im Testprotokoll |
| `rows`, `columns` | für einen Fächer 1 und die Anzahl der Felder. `rows` mal `columns` muss die Anzahl der Einträge in `patches` ergeben, sonst startet die Software nicht |
| `illuminant` | Lichtart, für die die Quelle die Werte angibt: `"D65"` oder `"D50"`. Fehlt die Angabe, gilt D65. Werte für D50 rechnet die Software beim Lesen auf D65 um |
| `observer` | Beobachter, für den die Quelle die Werte angibt: `"2"` oder `"10"` (Grad). Fehlt die Angabe, gilt 2. **So eintragen, wie es in der Quelle steht**; im Beispiel steht 10, weil RAL-Werte in der Regel so angegeben sind. Die Software rechnet den Beobachter nicht um, sie merkt ihn sich nur |
| `patches[].name` | Bezeichnung, wie sie auf dem Streifen steht (Nummer und Name). Diesen Text zeigt das Gerät, wenn es das nächste Feld verlangt |
| `patches[].lab` | Sollwert als L, a, b mit Dezimalpunkt, genau wie in der Quelle, ohne eigene Umrechnung |

So trägt das Team die Werte ein:

1. Die 20 bis 24 Streifen auswählen und in eine feste Reihenfolge bringen. Die Reihenfolge in der Datei ist die Reihenfolge, in der das Gerät die Felder verlangt, bei der Kamera und beim Sensor.
2. Am Laptop die Datei in einem Texteditor anlegen: je Streifen eine Zeile mit Bezeichnung und den drei Werten aus der oben eingetragenen Quelle. `columns` auf die Anzahl setzen.
3. Auf den Pi kopieren und die Software neu starten:

   ```bash
   scp referenzkarte.json <Benutzer>@10.42.0.1:klex/data/referenzkarte.json
   ssh <Benutzer>@10.42.0.1 sudo systemctl restart klex
   ```
4. Prüfen, dass die Datei gelesen wird (am Pi, im Ordner `klex`):

   ```bash
   .venv/bin/python -c "from klex.config import load_settings; from klex.color import load_reference_card; c = load_reference_card(load_settings()); print(c.name, len(c.patches))"
   ```

   Erwartet: der Name und die Anzahl der Felder. Wofür die Werte gelten, zeigt `print(c.stated_for)` an derselben Stelle, zum Beispiel `D65, 10°`; so steht es auch im Eintrag von T04. Ein Tippfehler in der Datei erscheint hier als Fehlermeldung.
5. Die Datei auch in den Projektordner legen. Sie ist Teil der täglichen Sicherung.

**Was die Werte bedeuten, und was nicht.**

- RAL-Werte sind in der Regel für die Lichtart D65 und den **10-Grad-Beobachter** angegeben (in der Datei: `"illuminant": "D65", "observer": "10"`, von der Software als `D65, 10°` angezeigt). kleX rechnet überall mit D65 und dem **2-Grad-Beobachter** (wie sRGB). Die beiden Beobachter lassen sich ohne die Spektren der Farbfelder nicht ineinander umrechnen. Die Werte werden deshalb so eingetragen, wie die Quelle sie nennt, mit Lichtart und Beobachter, und die Quelle wird oben notiert.
- Für das Mischen ist das kein Fehler: Kamera und Sensor lernen dieselben Zahlen vom selben Fächer. Was die Kamera erfasst und was der Sensor in der Mischung misst, liegt auf derselben Skala.
- Eine direkt eingegebene Zielfarbe (Hex, RGB oder CIELAB, F13) liegt dagegen auf der Skala des 2-Grad-Beobachters und damit leicht neben der Skala des Fächers. Die Abweichung ist klein gegenüber dem Grenzwert der Mischung, aber sie ist da (`docs/abweichungen.md`).
- Gedruckte Farbfelder weichen etwas vom Nennwert ab und bleichen mit den Jahren aus. Den Fächer geschlossen und dunkel lagern, die Felder nicht mit den Fingern anfassen.
- Glänzende Fächer spiegeln. Spiegelt die Beleuchtung im Feld, misst die Kamera einen hellen Fleck: Die Software meldet dann «nicht einfarbig». Den Streifen flach und leicht anders hinlegen, bis kein Glanzlicht im Messort liegt. Ein matter Fächer ist die bessere Wahl.

## 2. Kamera kalibrieren (F11, F53)

Zwei Wege führen zur selben Kamerakalibrierung. Für den Farbfächer gilt Weg A. Weg B bleibt für eine Karte mit Raster.

> Im Abschnitt **Kamera** der Ansicht Kalibrierung stehen beide Wege nebeneinander: «Mit Farbfächer (Einzelfelder)» und «Mit Referenzkarte». Der empfohlene steht zuerst; das ist Weg A, ausser `control.camera_calibration_default` ist auf `card` gestellt. **Ist die Referenz eine Liste** (`"rows": 1` in `referenzkarte.json`, wie beim Fächer), gilt immer Weg A: Die Kalibrierung mit einer Karte lehnt das Gerät dann ab («Die geladene Referenz ist eine Liste einzelner Farbfelder ohne Raster. Bitte die Kamerakalibrierung mit Einzelfeldern verwenden.»), und die Einstellung spielt keine Rolle.

### Weg A: einzelne Farbfelder (Farbfächer)

**Einmalig vorher: den Messort einstellen.** Der Messort ist der Ausschnitt des Bilds, den ein Farbfeld ganz bedecken muss. Standard sind die mittleren 20 % des Bilds in Breite und Höhe (`vision.patch_region = [0.4, 0.4, 0.6, 0.6]`: links, oben, rechts, unten als Anteile des Bilds). Am Gerät:

1. Einen Streifen so in die Fotobox legen, wie er später immer liegen soll, flach, das Farbfeld in der Bildmitte. Die übrigen Streifen des Fächers wegklappen, sodass sie nicht im Messort liegen. Den Platz am Boden markieren (Anschlag oder Strich).
2. Dienst anhalten, `.venv/bin/python tools/kameratest.py`, das Bild `kameratest.png` auf dem Laptop ansehen.
3. Im Bild ablesen, wo das Farbfeld liegt, und einen Ausschnitt wählen, der rundum deutlich innerhalb des Felds bleibt (kein Rand, keine Beschriftung). Als Anteile der Bildbreite und Bildhöhe in `data/klex.toml` eintragen:

   ```toml
   [vision]
   patch_region = [0.42, 0.38, 0.58, 0.62]
   ```
4. Dienst wieder starten. Der Messort gilt danach für jede Aufnahme eines Farbfelds, auch für T04.

**Die Kalibrierung.**

1. Im Abschnitt **Kamera**, Kasten «Mit Farbfächer (Einzelfelder)», auf «Mit Farbfächer kalibrieren».
2. **Weissbild.** Das Gerät fordert auf: «Fotobox leeren und Weissbild aufnehmen (empfohlen) oder überspringen». Fotobox leeren, Tür schliessen, «Weissbild aufnehmen». Aus diesem Bild des leeren Bodens bestimmt die Software, wie stark das Bild zum Rand hin dunkler wird. Ohne Weissbild stimmen die Farben nur am Messort; ein Gegenstand, der bis zum Bildrand reicht, wird am Rand zu dunkel gemessen. Darum nicht «Ohne Weissbild weiter» wählen. Ist der Boden fleckig oder ungleichmässig hell, ein weisses Blatt einlegen.
3. **Farbfeld um Farbfeld.** Das Gerät nennt das nächste Feld mit seiner Bezeichnung und zeigt seine Farbe: «Feld «Name» einlegen». Den Streifen an die Markierung legen, sodass er den Messort ganz bedeckt, Tür schliessen, «Feld «Name» aufnehmen». Das Gerät wertet das Bild sofort aus und führt mit, wie viele brauchbare Felder vorliegen und wie viele mindestens nötig sind.
4. Weiter, bis «Alle Felder sind aufgenommen» erscheint. In der Liste der Felder lässt sich jedes Feld mit «Wiederholen» noch einmal aufnehmen (ersetzt die frühere Aufnahme) oder wieder entfernen, zum Beispiel nach einem falschen Streifen. «Weissbild wiederholen» nimmt das Weissbild neu auf (nach «Ohne Weissbild weiter»: «Weissbild nachholen»).
5. **«Kalibrierung berechnen und speichern»**, sobald mindestens 7 brauchbare Felder vorliegen, besser erst nach allen. Die Software berechnet die Korrektur, **speichert sie sofort mit Datum** und verwendet sie. Sie zeigt den mittleren Restfehler und die Abweichung jedes einzelnen Felds.
6. Die Abweichungen je Feld ansehen. Ein einzelnes Feld mit deutlich grösserem Wert als die anderen ist verdächtig: falscher Streifen, Tippfehler im Sollwert, Glanzlicht. Dieses Feld neu aufnehmen oder entfernen und «Neu berechnen und speichern». Der Ablauf bleibt dafür offen; «Geändert seit dem letzten Speichern» zeigt, dass eine Änderung noch nicht gespeichert ist, «Gespeichert und in Betrieb», dass sie gilt.
7. «Kalibrierung abschliessen» schliesst den Ablauf. Wurde noch nicht gespeichert, heisst der Knopf «Beenden ohne Speichern», und die bisherige Kalibrierung bleibt gültig.

Was zu erwarten ist: im Simulator ein mittlerer Restfehler um Delta E 0,5. Am Gerät sind Werte bis etwa 2 gut. Über 5 lehnt die Software die Kalibrierung ab.

Keine dieser Meldungen ist eine Störung; jeder Schritt lässt sich wiederholen:

| Meldung beginnt mit | Bedeutung | Abhilfe |
|---|---|---|
| Das Weissbild ist nicht brauchbar | die Box ist nicht leer, der Boden ungleichmässig beleuchtet oder das Bild überbelichtet | Box leeren, Tür schliessen, weisses Blatt einlegen; Belichtung senken (Abschnitt 0, Punkt 5) |
| Das Farbfeld ist nicht auswertbar | das Feld bedeckt den Messort nicht ganz, liegt schief, spiegelt, oder der Messort ist zu klein eingestellt | Streifen an die Markierung legen, Glanzlicht vermeiden; `vision.patch_region` prüfen. Es wurde nichts aufgenommen |
| Das Farbfeld «Name» ist überbelichtet und zählt nicht | ein Kanal ist am Anschlag | bei einem einzelnen sehr hellen Feld hinnehmen; bei mehreren die Belichtung senken und von vorn beginnen |
| Die Kalibrierung lässt sich nicht berechnen | zu wenige brauchbare Felder, die Farben sind einander zu ähnlich, oder die Aufnahmen passen nicht zu den Sollwerten | mehr und verschiedenere Felder aufnehmen; Reihenfolge der Streifen und `referenzkarte.json` prüfen |
| Kamerakalibrierung gespeichert: n Farbfelder, mittleres Delta E x | gelungen | |

### Weg B: Karte mit Raster (Alternative)

Für eine Referenzkarte, deren Felder in Zeilen und Spalten liegen und die als Ganzes in ein Bild passt. `data/referenzkarte.json` beschreibt dann das Raster (`rows` und `columns` der Karte, Felder zeilenweise von links oben).

1. Im Abschnitt **Kamera**, Kasten «Mit Referenzkarte», auf «Mit Referenzkarte kalibrieren».
2. Referenzfarbkarte in die Fotobox legen. Sie muss an dem Ort liegen, den `vision.card_region` beschreibt (Standard: Die Karte füllt das ganze Bild; sonst die vier Anteile links, oben, rechts, unten in `data/klex.toml` eintragen). Es gibt keine automatische Kartenerkennung. Tür schliessen.
3. «Referenzkarte aufnehmen». Die Software berechnet die Korrektur und zeigt den **Restfehler** in Delta E (die mittlere Abweichung auf den Feldern der Karte).
4. Ist der Restfehler klein, «Kalibrierung speichern». Sonst die Lage der Karte korrigieren und «Erneut aufnehmen».

Gelingt es nicht, meldet das Gerät «Die Referenzkarte ist nicht auswertbar» mit dem Grund (Feld nicht einfarbig oder zu klein: Karte liegt nicht am eingestellten Ort; zu wenige brauchbare Felder: Bild überbelichtet; Aufnahmen passen nicht zu den Sollwerten: falsche oder verdrehte Karte, leere Fotobox).

Mit einem Fächer (`"rows": 1`) ist Weg B nicht möglich: Ein Bild kann nicht alle Streifen in einem Raster zeigen, und das Gerät lehnt die Kalibrierung mit Karte dann ab.

### Prüfung (T04)

`.venv/bin/python -m klex.protokoll T04 --wer "Name"`. Das Programm wählt sechs Felder, gleichmässig über die Liste verteilt, und nimmt jedes fünfmal auf. Nach einer Kalibrierung aus Einzelfeldern (Weg A) verlangt es die sechs Streifen nacheinander mit ihrer Bezeichnung und wartet jedes Mal, bis der Streifen am Messort liegt. Nach einer Kalibrierung mit Karte (Weg B) bleibt die Karte für alle Aufnahmen in der Fotobox. Bestanden, wenn kein Feld um mehr als Delta E 3 streut. Der Eintrag nennt zu jedem Feld auch die Abweichung vom Sollwert.

## 3. Farbsensor kalibrieren (F41, F53)

Gebraucht werden der weisse Untergrund (leerer Becher an der Becherposition) und **derselbe Farbfächer wie bei der Kamera, dieselben Streifen in derselben Reihenfolge**. Der Fächer wird hier ein zweites Mal durchgearbeitet: Kamera und Sensor sind zwei getrennte Abläufe, weil ein Feld nie gleichzeitig in der Fotobox und über dem Becher liegen kann. Jedes Feld muss an die **Messposition**, also dorthin, wo sonst die Oberfläche der Flüssigkeit beziehungsweise der Becherboden ist, in gleichem Abstand und gleicher Lage. Die einzelnen Streifen des Fächers lassen sich dafür flach über die Becherposition legen; wie sie dort reproduzierbar gehalten werden (Auflage oder Halterung auf Höhe der Messposition), legt die Konstruktion fest und wird hier ergänzt, sobald es feststeht. Die Messgeometrie ist Teil der Kalibrierung: Abstand, Lage und Abschirmung mit einem Foto dokumentieren.

1. Im Abschnitt **Farbsensor** auf «Sensor kalibrieren».
2. **Dunkelwert:** Klappe schliessen, «Dunkelwert messen». Die Software schaltet die Beleuchtung des Sensors dafür aus.
3. **Weisswert:** leeren Becher auf den weissen Untergrund stellen, «Weisswert messen».
4. **Farbfelder:** Die Software nennt das nächste Feld mit Namen. Feld an die Messposition legen, «Feld messen». Feld um Feld, bis alle gemessen sind. Gemessene Felder tragen in der Übersicht einen Punkt; ein Feld antippen misst es neu, wenn es verrutscht war.
5. «Kalibrierung speichern» ist ab drei Feldern möglich. **Alle Felder der Liste messen:** Mit wenigen Feldern stimmt die Farbskala nur ungefähr. Anders als bei der Kamera wird hier erst mit «Kalibrierung speichern» gespeichert.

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

Das Programm sagt bei jedem Schritt, was zu tun ist (Becher wechseln, Menge ablesen, Not-Aus drücken) und wartet. Die Einträge liegen danach in `data/protokoll/testprotokoll.md`; Fotos von Hand ergänzen. Der Ordner `data/protokoll/` ist Teil der täglichen Sicherung des Pi (`docs/installation.md`, Datensicherung). Die Formulare für die Tests ohne Softwareteil stehen in `docs/testformulare.md`.

Die Rezepte von T09 und T17 und die Mischung von T05 sind in `protokoll.repeat_recipes` festgelegt (drei Rezepte zu 50 ml). Sobald das Team eigene Rezepte gewählt hat, dort eintragen.

## Sichern

Nach einer Kalibriersitzung die Daten sichern (`./deploy/backup.sh`, siehe `docs/installation.md`) und das Archiv in den Projektordner legen. Kalibrierungen, Datenpunkte und Modell liegen in `data/klex.sqlite3` und `data/models/`.
