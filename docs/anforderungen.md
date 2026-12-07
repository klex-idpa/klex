# Anforderungen kleX (Auszug aus dem Pflichtenheft v1.1)

Quelle: Pflichtenheft kleX v1.1 (liegt im Projektordner des Teams, nicht in diesem Repository). Bei Widerspruch gilt das Pflichtenheft. Jeder Commit nennt die IDs, die er umsetzt.

Prioritäten: **Muss** = Grundlage der Abnahme. **Soll** = angestrebt, Verfehlen mit Begründung zulässig. **Kann** = nur wenn Zeit bleibt (wird hier nicht gebaut).

Werte mit "vorläufig" liegen alle in der Konfiguration (`klex/config.py`) und werden nie im Code fest verdrahtet.

## Bedienung und Zustandsführung

| ID | Prio | Anforderung |
|---|---|---|
| F01 | Muss | Gegenstand (bis etwa 6 x 6 x 6 cm) in Fotobox einlegen und entnehmen; Tür schirmt Umgebungslicht ab. (Mechanik) |
| F02 | Muss | Bedienung über Web-Dashboard im Browser eines externen Laptops. Der Pi stellt ein eigenes WLAN (Access Point) mit fester Adresse bereit; kein Internet nötig. |
| F03 | Muss | Feste Zustandsfolge: Leerlauf, Erfassen, Auswahl, Rezept, Dosieren, Rühren, Messen, Bewerten, Korrigieren, Fertig, Abbruch. Aktoren laufen nur in den dafür vorgesehenen Zuständen. |
| F04 | Muss | Statusdisplay (1,54-Zoll-LCD, SPI) zeigt Zustand als Text, Korrekturdurchgang (z. B. 3/6) und letzte Abweichung als Delta E. Bei Abbruch oder Störung den Grund (F61, F63). Keine Bedienung am Display. |
| F05 | Muss | Laufender Vorgang lässt sich über das Dashboard jederzeit abbrechen; Abbruch wird protokolliert. |
| F06 | Muss | Nach dem Einschalten Start im Leerlauf. Bis zur Initialisierung kein Steuersignal an Pumpen oder Rührer; ein Vorgang startet nur auf Befehl über das Dashboard. |

## Farberkennung

| ID | Prio | Anforderung |
|---|---|---|
| F10 | Muss | Kamera mit festen Einstellungen (Belichtung, Verstärkung, Weissabgleich, Fokus fixiert, keine Automatik); Einstellungen in der Software hinterlegt. |
| F11 | Muss | Einmalige Kalibrierung mit Referenzfarbkarte (CIELAB-Werte vom Hersteller): Karte unter Fotobox-Beleuchtung mit festen Einstellungen aufnehmen, pro Farbfeld Mittelwert der Bildpunkte, per Methode der kleinsten Quadrate eine Korrekturmatrix Kamerawerte nach CIELAB. Wiederholbar; nach jedem Umbau neu. |
| F12 | Muss | Dominante Farben des Gegenstands ermitteln (Clustering der Bildpunkte im CIELAB-Raum, drei bis fünf Farben). Der Benutzer wählt eine als Zielfarbe. |
| F13 | Muss | Alternativ Zielfarbe direkt im Dashboard eingeben (Hex, RGB oder CIELAB). |
| F14 | Soll | Erkennung derselben Referenzfarbe streut bei Wiederholung um weniger als Delta E 3 (vorläufig). |

## Mischmodell und Rezeptberechnung

| ID | Prio | Anforderung |
|---|---|---|
| F20 | Muss | Mischmodell sagt aus den Anteilen der fünf Ausgangsflüssigkeiten die resultierende Farbe (CIELAB) vorher. Erstellt aus Messdaten des Geräts (F51), nicht aus Herstellerangaben. Ein Teil der Datenpunkte für Training, der Rest für Prüfung (T06). |
| F21 | Muss | Rezept durch Optimierer: Anteile so, dass Delta E 2000 zwischen Modellvorhersage und Zielfarbe minimal wird. Nebenbedingungen: keine negativen Anteile, Summe 100 %, Gesamtvolumen gemäss F32. Numerisch mit `scipy.optimize`. |
| F22 | Muss | Vor dem Start Rezept und erwartete Abweichung anzeigen. Überschreitet die erwartete Abweichung eine Schwelle (vorläufig Delta E 10), gilt die Zielfarbe als nicht erreichbar und der Vorgang wird nicht gestartet. |
| F23 | Muss | Erste Mischung bewusst auf eine hellere Zielfarbe berechnen (vorläufig L um 5 erhöht), damit Korrekturen durch Hinzufügen möglich bleiben. |
| F24 | Soll | Zwei Modellvarianten umsetzen und im Testprotokoll vergleichen: kleines neuronales Netz (fünf Anteile auf drei CIELAB-Werte) und lineares Absorptionsmodell auf den Spektralkanälen des Farbsensors. Im Betrieb die Variante mit dem kleineren mittleren Delta E auf den Prüfdaten. |

## Dosierung und Vermischung

| ID | Prio | Anforderung |
|---|---|---|
| F30 | Muss | Fünf Peristaltikpumpen einzeln ansteuerbar. Immer nur eine Pumpe gleichzeitig; Anteile werden nacheinander dosiert. |
| F31 | Muss | Zeitgesteuerte Dosierung über die kalibrierte Fördermenge jeder Pumpe (ml pro Sekunde, inklusive Nachlauf). Kalibrierung pro Kanal mit der tatsächlichen Flüssigkeit, in der Software hinterlegt. Die Software führt die dosierte Zusammensetzung im Becher. |
| F32 | Muss | Gesamtvolumen im Becher höchstens 100 ml inklusive aller Korrekturen. Erstmischung 50 ml (vorläufig); die übrigen 50 ml für Korrekturen. |
| F33 | Muss | Nach jeder Dosierung automatisch vermischen. Rührer ein und aus, definierte Rühr- und Beruhigungszeit vor der Messung. |
| F34 | Soll | Dosiergenauigkeit pro Kanal innerhalb ±5 % der Sollmenge (vorläufig). Sonst Wägezelle als Rückfallebene prüfen (Kann). |
| F35 | Kann | Stabrührer als Rückfallebene. |

## Selbstkontrolle und Korrektur

| ID | Prio | Anforderung |
|---|---|---|
| F40 | Muss | Spektralfarbsensor AS7341 misst die frische Mischung im Becher: feste Position über dem Becher, eigene Beleuchtung, abgeschirmt. Ein Messwert ist der Mittelwert mehrerer Einzelmessungen (vorläufig 10). |
| F41 | Muss | Sensor gegen dieselbe Referenz wie die Kamera kalibrieren (gleiche CIELAB-Skala): Dunkelwert (Beleuchtung aus), Weisswert (weisser Untergrund), dann Felder der Referenzkarte an der Messposition, Korrekturmatrix Sensorkanäle nach CIELAB per Ausgleichsrechnung. Messgeometrie ist Teil der Kalibrierung und wird dokumentiert. |
| F42 | Muss | Nach jeder Messung Delta E 2000 (CIEDE2000, Bibliothek `colour-science`) zur Zielfarbe. Unter dem Grenzwert endet der Vorgang als erreicht. |
| F43 | Muss | Über dem Grenzwert berechnet der Optimierer eine Nachdosierung (nur Hinzufügen) auf Basis der bekannten Zusammensetzung: Zugabemengen pro Kanal, bei denen die Mischung laut Modell den kleinsten Farbabstand ergibt; Gesamtvolumen gemäss F32. Danach dosieren, rühren, erneut messen. |
| F44 | Muss | Der Korrekturkreislauf endet spätestens bei: maximale Anzahl Durchgänge (vorläufig 6), maximales Volumen (100 ml), maximale Gesamtzeit (vorläufig 10 Minuten), oder wenn eine Verbesserung nur durch Entnahme möglich wäre. Ende mit Abbruchgrund. |
| F45 | Muss | Jeder Durchgang wird mit Zeitstempel, Zielfarbe, dosierten Mengen, Messwert, Delta E und Ergebnis oder Abbruchgrund in einer lokalen Datenbank gespeichert. Protokolle als CSV exportierbar. |
| F46 | Soll | Zielfarben im erreichbaren Farbraum mit Delta E 2000 unter 5 in höchstens sechs Durchgängen (vorläufig). |

## Betriebsarten

| ID | Prio | Anforderung |
|---|---|---|
| F50 | Muss | Mischbetrieb: Erfassen oder Eingabe, Auswahl, Rezept, Start, Dosieren, Rühren, Messen, Korrigieren, Ergebnis und Protokoll. |
| F51 | Muss | Kalibrier- und Datenerfassungsmodus: vorgegebene oder zufällige Rezepte dosieren, Ergebnis messen, Rezept und Messwert als Datenpunkt speichern. Mehrere Datenpunkte kumulativ in einem Becher (nach jeder Zugabe messen). |
| F52 | Soll | Selbsttest: Felder der Referenzfarbkarte im erreichbaren Farbraum als Zielfarben (standardmässig drei pro Durchlauf), je vollständiger Mischbetrieb, Delta E pro Durchgang und Anzahl Durchgänge protokollieren, Zusammenfassung im Dashboard. Vor jeder Zielfarbe auf Bestätigung des Becherwechsels warten. |
| F53 | Muss | Kalibrierfunktionen im Dashboard mit geführtem Ablauf. Pumpen: gewählte Pumpe läuft feste Zeit, Benutzer gibt gemessene Menge ein, Software berechnet Fördermenge. Kamera: Referenzkarte, Aufnahme, Korrekturmatrix. Sensor: Dunkel- und Weisswert, Referenzkarte, Korrekturmatrix. Jede Kalibrierung mit Datum gespeichert. |

## Sicherheit und Störungen

| ID | Prio | Anforderung |
|---|---|---|
| F60 | Muss | Not-Aus-Taster trennt die Versorgung von Pumpen und Rührer hardwareseitig. Ein zweiter Kontakt meldet die Betätigung an einen GPIO-Eingang. |
| F61 | Muss | Bei Betätigung: Zustand Abbruch, Vorgang einfrieren (Rezept, Durchgang, dosierte Mengen, letzter Messwert), Not-Aus protokollieren, im Dashboard und auf dem Statusdisplay anzeigen. |
| F62 | Muss | Nach dem Entriegeln bleibt das Gerät im Zustand Abbruch, bis der Benutzer im Dashboard quittiert. Kein automatischer Wiederanlauf. |
| F63 | Muss | Störungen (fehlende Sensorantwort, fehlende Kamera, Zeitüberschreitung, Verbindungsabbruch zum Dashboard) führen zu einem sicheren Halt der Aktoren und werden protokolliert und angezeigt. |

## Gehäuse und Mechanik (nicht Software)

F70 bis F73: feste Becherposition, gemeinsamer Dosierkopf, Wartungsklappen, feste Montage von Kamera, Beleuchtung und Sensor.

## Qualitätsziele

| ID | Prio | Anforderung |
|---|---|---|
| Q01 | Soll | Erstmischung (Dosieren, Rühren, erste Messung) höchstens drei Minuten (vorläufig). |
| Q02 | Muss | Kamera-, Beleuchtungs- und Sensorposition unverändert zwischen Kalibrierung und Betrieb; nach Umbau neu kalibrieren. |
| Q03 | Muss | Nach Einbau ins Gehäuse vollständig neu prüfen. |
| Q04 | Muss | Software startet nach dem Einschalten automatisch als Dienst; betriebsbereit ohne Tastatur oder Bildschirm. |
| Q05 | Muss | Kalibrierdaten, Modelle und Protokolle liegen lokal auf dem Pi und werden regelmässig gesichert (Projektordner und GitHub). |
| Q06 | Soll | Dashboard zeigt Zustandsänderungen innerhalb einer Sekunde. |

## Dashboard (Kapitel 4.2)

Vier Ansichten: **Mischen** (Zielfarbe wählen oder eingeben, Rezept und erwartete Abweichung, Start und Abbruch, Live-Status mit Delta E pro Durchgang und Soll-Ist-Farbfeld), **Betriebsarten** (Datenerfassung, Selbsttest), **Kalibrierung** (Kamera, Sensor, Pumpen), **Protokoll** (Historie mit Export). Not-Aus und Störungen erscheinen in jeder Ansicht als Meldung. Schaltflächen sind nur in den vorgesehenen Zuständen aktiv: Start nur im Leerlauf bzw. nach der Auswahl, Abbruch während eines Vorgangs, Quittieren nur im Zustand Abbruch.

## Hardware (Kapitel 4.3, 6)

- Raspberry Pi 5 (8 GB), Raspberry Pi OS, Python.
- PCA9685 über I2C (VCC 3,3 V, V+ frei) liefert PPM für fünf DFRobot DFR0523 Peristaltikpumpen (5 V vom MeanWell GST60A05-P1J, eigene Stromverteilung).
- Magnetrührplatte (schaltbar), Spektralsensor AS7341 (I2C), Raspberry Pi Camera Module 3 (picamera2), 1,54-Zoll-LCD (SPI), Not-Aus zweipolig mit Meldekontakt an GPIO.
- Flüssigkeiten: Ecoline Cyan 578, Magenta 337, Gelb 205, Schwarz 700, fünfter Kanal Wasser oder Weiss 100 (Entscheid offen).

## Tests mit Softwarebezug (Kapitel 8)

| Test | Prüft | Kurzfassung und Kriterium |
|---|---|---|
| T02 | F30, F06 | Jede Pumpe einzeln starten und stoppen; nach Neustart läuft keine Pumpe ohne Befehl. |
| T03 | F31, F34 | Pro Kanal fünfmal 20 ml dosieren; jede Ausgabe innerhalb ±5 % (vorläufig); Nachlauf reproduzierbar. |
| T04 | F10 bis F14 | Sechs Referenzfelder je fünfmal erfassen; Streuung unter Delta E 3 (vorläufig). |
| T05 | F40, F41 | Dieselbe Mischung zehnmal messen; Streuung unter Delta E 2 (vorläufig). |
| T06 | F20, F24 | Modell auf Teil der Daten trainieren, am Rest prüfen; beide Varianten vergleichen. |
| T07 | F42 bis F46 | Fünf Referenzfarben mischen; Grenzwert (vorläufig Delta E 5) in höchstens sechs Durchgängen. |
| T08 | F22, F44 | Nicht erreichbare Farbe wird vor dem Start abgelehnt; Kreislauf endet an der ersten Grenze mit protokolliertem Grund; Volumen unter 100 ml. |
| T09 | F33 | Zweite Messung nach zusätzlicher Rührzeit weicht um weniger als Delta E 1 ab (vorläufig). |
| T11 | F60 bis F62 | Not-Aus beim Dosieren und Rühren: Aktoren stoppen, Abbruch angezeigt, kein Wiederanlauf bis zur Quittierung, protokolliert. |
| T12 | F63 | Sensor ab, Kamera ab, Dashboard getrennt: Aktoren stoppen, Störung angezeigt und protokolliert, danach wieder bedienbar. |
| T13 | F02, F04, F05, Q06 | Dashboard ohne Internet erreichbar; Zustandsänderungen innerhalb einer Sekunde; Display zeigt denselben Zustand. |
| T14 | Q01 | Vollständiger Ablauf dreimal; Erstmischung unter drei Minuten (vorläufig). |
| T15 | F51, F52 | Datenerfassung mit fünf kumulativen Zugaben; Selbsttest mit drei Zielfarben; alles gespeichert und exportierbar. |
| T17 | F31, F46 | Drei Rezepte je dreimal; Farbabweichung zwischen Wiederholungen unter Delta E 3 (vorläufig). |
