# Bedienung und Wartung: Softwareteil

Diese Anleitung beschreibt die Bedienung von kleX über das Dashboard, das Statusdisplay, den Not-Aus, den Becherwechsel, die Störungen und die Datensicherung. Sie ist der Softwareteil der Bedienungs- und Wartungsanleitung (Pflichtenheft Kapitel 9.1). Nachfüllen, Reinigung und Mechanik ergänzt das Team.

Voraussetzung: Das Gerät ist installiert und kalibriert (`docs/installation.md`, `docs/kalibrierung.md`).

## 1. Einschalten

1. Becherposition leer oder mit leerem Becher, Tür der Fotobox zu, Not-Aus entriegelt.
2. Netzteil der Pumpen und Netzteil des Raspberry Pi einschalten.
3. Warten, bis das Statusdisplay **Leerlauf** zeigt. Die Software startet von selbst (Q04).
4. Prüfen, dass die Beleuchtung der Fotobox leuchtet. Die Software kann das Licht weder schalten noch prüfen. Ist es aus, erkennt das Gerät falsche, zu dunkle Farben und meldet keine Störung.

Beim Einschalten und Hochfahren darf sich keine Pumpe und kein Rührer bewegen. Bewegt sich etwas: Not-Aus drücken, Gerät ausschalten, Verkabelung prüfen (`docs/installation.md`, Abschnitt 8).

Das Gerät beginnt immer im Leerlauf. Es setzt nie von selbst fort, was vor dem Ausschalten lief. Ein Vorgang, der durch Ausschalten unterbrochen wurde, steht im Protokoll als «Vorgang durch Neustart unterbrochen».

## 2. Laptop verbinden

1. Am Laptop das WLAN **kleX** wählen und das Passwort eingeben (bei der Installation festgelegt). Das Gerät hat kein Internet; die Meldung des Laptops dazu ist normal.
2. Im Browser `http://10.42.0.1` öffnen. Es erscheint das Dashboard mit der Ansicht «Mischen».

Das Dashboard zeigt den Zustand des Geräts laufend an, oben rechts in jeder Ansicht. Mehrere Laptops können gleichzeitig zusehen und bedienen («2 Dashboards offen»); das Gerät führt nie zwei Befehle gleichzeitig aus. Steht oben «Keine Verbindung zum Gerät», verbindet sich das Dashboard von selbst neu; bis dahin sind alle Schaltflächen gesperrt. **Während ein Vorgang läuft, muss mindestens ein Dashboard verbunden bleiben:** Bleibt die Verbindung länger als 5 Sekunden aus (Laptop zugeklappt, WLAN verlassen, Browser geschlossen), hält das Gerät sicher an und meldet die Störung «Verbindung zum Dashboard verloren». Im Leerlauf hat ein geschlossener Browser keine Folgen.

## 3. Die vier Ansichten des Dashboards

| Ansicht | Wofür |
|---|---|
| **Mischen** | Zielfarbe erfassen oder eingeben, Rezept und erwartete Abweichung ansehen, starten, abbrechen, den Vorgang verfolgen: Zustandsfolge, Farbfelder «Soll» und «Ist», Delta E pro Durchgang, Tabelle der Zugaben |
| **Betriebsarten** | Datenerfassung, Selbsttest, Mischmodell (neu erstellen, Vergleich der beiden Varianten) |
| **Kalibrierung** | Pumpen, Farbsensor, Kamera, je als geführter Ablauf; Datum und Güte jeder gültigen Kalibrierung |
| **Protokoll** | Export als CSV, Liste der Vorgänge (Zeile antippen zeigt die Durchgänge), Ereignisse |

In jeder Ansicht stehen oben der Zustand des Geräts und, wenn es eine gibt, die Meldung zu Not-Aus, Abbruch oder Störung, rot hinterlegt und mit der Schaltfläche «Quittieren». Darunter erscheinen Hinweise des Geräts und abgelehnte Befehle als Zeile. Läuft gerade eine andere Betriebsart, sagt die Ansicht das und bietet «Dorthin wechseln».

**Schaltflächen sind nur aktiv, wenn der Befehl im Moment möglich ist.** Start nur mit einem erreichbaren Rezept, Abbrechen nur während eines Vorgangs, Quittieren nur im Zustand Abbruch. Eine graue Schaltfläche ist kein Fehler: Das Gerät ist in einem Zustand, in dem dieser Befehl nicht vorgesehen ist.

| Zustand | Bedeutung | Bewegt sich etwas? |
|---|---|---|
| Leerlauf | bereit, wartet auf einen Befehl | nein |
| Erfassen | Kamera nimmt den Gegenstand auf | nein |
| Auswahl | die gefundenen Farben stehen zur Wahl | nein |
| Rezept | Rezept und erwartete Abweichung werden gezeigt | nein |
| Dosieren | eine Pumpe läuft | eine Pumpe |
| Rühren | der Rührer läuft, danach Beruhigungszeit | Rührer |
| Messen | der Farbsensor misst | nein |
| Bewerten | Delta E zur Zielfarbe wird berechnet | nein |
| Korrigieren | die Nachdosierung wird berechnet | nein |
| Fertig | Vorgang beendet, Ergebnis wird gezeigt | nein |
| Abbruch | angehalten durch Abbruch, Not-Aus oder Störung; wartet auf Quittieren | nein |

## 4. Ein Mischvorgang Schritt für Schritt

1. **Leeren, sauberen Becher einsetzen.** Das Gerät geht bei jedem Start eines Mischvorgangs von einem leeren Becher aus. Es kann nicht prüfen, ob der Becher leer ist.
2. **Zielfarbe bestimmen**, auf einem von zwei Wegen:
   - *Erfassen:* Gegenstand (bis etwa 6 x 6 x 6 cm) in die Fotobox legen, Tür schliessen, «Gegenstand in der Fotobox erfassen». Das Gerät zeigt bis zu fünf Farben des Gegenstands mit ihrem Flächenanteil, die grösste zuerst. Eine davon antippen. Meldet das Gerät «Kein Gegenstand erkannt», ist die Box leer oder der Gegenstand hat die Farbe des Bodens.
   - *Eingeben:* unter «Oder direkt eingeben» Hex (zum Beispiel `#7d6b3a`), RGB oder CIELAB wählen, Wert eingeben, «Rezept berechnen».
3. **Rezept prüfen.** Das Gerät zeigt die fünf Mengen der Erstmischung (zusammen 50 ml) und die **erwartete Abweichung** als Delta E. Sie sagt, wie nahe das Gerät der Farbe mit seinen fünf Flüssigkeiten überhaupt kommen kann.
   - Liegt sie über 10, meldet das Gerät **«Diese Farbe ist nicht erreichbar»**, und «Mischen starten» bleibt gesperrt. Eine andere Farbe wählen. Leuchtende, sehr satte und deckend helle Farben liegen ausserhalb dessen, was sich aus transparenten Flüssigkeiten mischen lässt.
4. **«Mischen starten»** (oder «Verwerfen», um ohne Mischen zurück in den Leerlauf zu gehen). Das Gerät dosiert die Erstmischung (eine Pumpe nach der anderen), rührt, wartet, misst und zeigt das Delta E zur Zielfarbe. Die Erstmischung ist absichtlich etwas heller als das Ziel, damit das Gerät durch Hinzufügen korrigieren kann.
5. **Korrekturen laufen von selbst.** Liegt das Delta E über dem Grenzwert (5), berechnet das Gerät eine Zugabe, dosiert, rührt und misst erneut. Das Dashboard zeigt jeden Durchgang.
6. **Fertig.** Der Vorgang endet mit einem dieser Ergebnisse:

   | Anzeige | Bedeutung |
   |---|---|
   | Zielfarbe erreicht | Delta E unter dem Grenzwert |
   | Maximale Anzahl Durchgänge erreicht | sechs Durchgänge sind gemessen |
   | Maximales Volumen erreicht | der Becher ist mit 100 ml voll |
   | Maximale Gesamtzeit erreicht | zehn Minuten sind um, oder der nächste Durchgang hätte nicht mehr hineingepasst |
   | Keine Verbesserung durch Zugabe möglich | die Mischung ist zu dunkel oder zu satt geworden; nur Entnehmen würde helfen |

   In den letzten vier Fällen ist die Farbe so nahe, wie das Gerät gekommen ist; das letzte Delta E steht dabei.
7. **Becher entnehmen**, dann «Neuer Vorgang». Das Gerät geht zurück in den Leerlauf.

**«Vorgang abbrechen»** ist während des ganzen Vorgangs möglich. Pumpen und Rührer stehen sofort, das Gerät geht in den Zustand Abbruch und muss quittiert werden (Abschnitt 6). Die bis dahin dosierten Mengen stehen im Protokoll. Vor dem Start (bei der Auswahl oder beim Rezept) führt «Verwerfen» direkt zurück in den Leerlauf.

Eine Erstmischung dauert rund eine Minute, jeder Korrekturdurchgang etwa eine halbe (Werte aus dem Simulator mit 1 ml/s; am Gerät zu messen).

## 5. Statusdisplay

Das Display am Gerät zeigt dasselbe wie das Dashboard, in Kurzform. Es dient nur der Anzeige; bedient wird am Laptop.

| Zeile | Inhalt |
|---|---|
| gross, oben | Zustand, zum Beispiel **Dosieren** |
| Durchgang | laufender Durchgang und Maximum, zum Beispiel 3/6 |
| Delta E | Abweichung der letzten Messung zur Zielfarbe |
| unten | bei Fertig und Abbruch der Grund, zum Beispiel «Zielfarbe erreicht», «Not-Aus betätigt», «Störung Farbsensor: keine Antwort» |

Ein dunkles oder eingefrorenes Display hält den Betrieb nicht an (es kann sich nicht melden). Massgebend ist dann das Dashboard.

## 6. Not-Aus und Quittieren

**Not-Aus drücken** trennt die 5-V-Versorgung von Pumpen und Rührer sofort, unabhängig von der Software. Die Software meldet es:

1. Zustand **Abbruch**, Meldung «Not-Aus betätigt» im Dashboard und auf dem Display.
2. Der Vorgang ist eingefroren: Rezept, Durchgang, bis dahin dosierte Mengen und die letzte Messung bleiben sichtbar und stehen im Protokoll.
3. Solange der Taster gedrückt ist, nimmt das Gerät keinen Befehl an.

**Weiter nach einem Not-Aus:**

1. Ursache beheben.
2. Taster entriegeln. Es läuft nichts wieder an; das Gerät bleibt im Zustand Abbruch.
3. Im Dashboard **«Quittieren»** (in der roten Meldung oben). Erst jetzt nimmt die Software die Hardware neu in Betrieb und geht in den Leerlauf.
4. Den Becher leeren. Ein abgebrochener Vorgang lässt sich nicht fortsetzen; die nächste Mischung beginnt neu.

Dasselbe Quittieren gilt nach einem Abbruch im Dashboard und nach jeder Störung.

Der Not-Aus wirkt in jedem Zustand, auch im Leerlauf. Zeigt das Gerät «Not-Aus betätigt», obwohl niemand gedrückt hat, ist die Leitung des Meldekontakts unterbrochen: Das ist Absicht, ein abgerissenes Kabel zählt als gedrückt.

## 7. Becherwechsel

| Wann | Was tun |
|---|---|
| vor jedem Mischvorgang | leeren, sauberen Becher einsetzen |
| nach «Fertig» | Becher entnehmen, «Neuer Vorgang» |
| Datenerfassung: das Gerät verlangt den Becherwechsel | Becher leeren und ausspülen oder frischen einsetzen, dann «Becher gewechselt» |
| Selbsttest: vor jeder Zielfarbe | leeren Becher einsetzen, dann «Becher gewechselt, mischen»; erst danach beginnt die nächste Mischung |
| nach Abbruch, Not-Aus oder Störung | Becher leeren; der Inhalt gehört zu keinem gültigen Vorgang mehr |

Immer denselben Bechertyp verwenden und ihn an dieselbe Stelle setzen: Die Messung hängt von Becher, Untergrund und Füllhöhe ab. Das Gerät dosiert nie mehr als 100 ml in einen Becher.

**Wichtig:** Das Gerät merkt nicht, ob wirklich ein leerer Becher steht. Wer den Becherwechsel bestätigt, ohne zu wechseln, bekommt eine falsche Mischung und im schlimmsten Fall einen überlaufenden Becher.

## 8. Betriebsarten

**Datenerfassung** und **Mischmodell neu erstellen** beschreibt `docs/kalibrierung.md`, Abschnitte 4 und 5.

**Selbsttest.** Prüft das ganze Gerät mit Farben der Referenz (Felder des Farbfächers aus `data/referenzkarte.json`), die im erreichbaren Farbraum liegen (Standard drei).

1. Ansicht Betriebsarten, Abschnitt Selbsttest: «Anzahl Zielfarben» wählen, «Selbsttest starten». Das Gerät wählt die Zielfarben und nennt sie.
2. Leeren Becher einsetzen, «Becher gewechselt, mischen». Das Gerät mischt die erste Zielfarbe wie in Abschnitt 4.
3. Für jede weitere Zielfarbe wieder: Becher wechseln, «Becher gewechselt, mischen».
4. Am Ende zeigt das Dashboard die Zusammenfassung: je Feld das Ziel, die Anzahl Durchgänge, das Delta E je Durchgang und das Ergebnis. «Selbsttest abschliessen» führt zurück in den Leerlauf.

Zwischen zwei Zielfarben lässt sich der Selbsttest mit «Selbsttest abbrechen» beenden. Meldet das Gerät «Kein Feld der Referenzkarte liegt im erreichbaren Farbraum», fehlt ein brauchbares Mischmodell.

## 9. Störungen und was zu tun ist

Bei jeder Störung hält das Gerät sicher an: Pumpen und Rührer aus, Zustand Abbruch, Meldung im Dashboard und auf dem Display, Eintrag im Protokoll. Vorgehen immer gleich: **Ursache beheben, quittieren, Becher leeren, neu beginnen.** Die eine Ausnahme ist eine Pumpe oder ein Rührer, die sich nicht abschalten lassen: Dann zuerst den Not-Aus (Abschnitt «Ausgang lässt sich nicht abschalten» unten).

| Meldung | Ursache | Was tun |
|---|---|---|
| Not-Aus betätigt | Taster gedrückt oder Leitung des Meldekontakts unterbrochen | Abschnitt 6 |
| Störung Farbsensor: keine Antwort | Sensor nicht verbunden | Stecker und Kabel des Sensors prüfen |
| Störung Farbsensor: Zeitüberschreitung | Sensor antwortet zu spät | Kabel prüfen, Gerät neu starten |
| Störung Farbsensor: fehlerhafte Antwort | Messung übersteuert (zu hell) oder Übertragungsfehler | Abschirmung schliessen; bleibt es, Verstärkung senken (`docs/installation.md`) |
| Störung Kamera: keine Antwort | Kamera nicht verbunden | Gerät **ausschalten**, Flachbandkabel prüfen, einschalten. Mit eingegebener Zielfarbe lässt sich auch ohne Kamera mischen |
| Störung Kamera: fehlerhafte Antwort | Kamera hält die festen Einstellungen nicht | `docs/installation.md`, Fehlersuche |
| Die Pumpen lassen sich nicht sicher abschalten. Sofort Not-Aus drücken und gedrückt lassen, bis der Fehler behoben ist. Der Becherinhalt ist unbekannt: Becher verwerfen. | der Treiber hat versucht, die Pumpen abzuschalten, und konnte nicht bestätigen, dass sie aus sind (im Protokoll: «Störung Pumpen: lässt sich nicht abschalten»). Eine Pumpe läuft womöglich weiter | Abschnitt «Ausgang lässt sich nicht abschalten» unten |
| Störung: Pumpenlauf unerwartet beendet | eine Pumpe wurde angehalten, ohne dass die Software es veranlasst hat | Versorgung der Pumpen und Not-Aus prüfen |
| Der Rührer lässt sich nicht sicher abschalten. Sofort Not-Aus drücken und gedrückt lassen, bis der Fehler behoben ist. | der Treiber hat versucht, den Rührer abzuschalten, und konnte nicht bestätigen, dass er aus ist (im Protokoll: «Störung Rührer: lässt sich nicht abschalten»). Der Rührer dreht womöglich weiter | Abschnitt «Ausgang lässt sich nicht abschalten» unten |
| Störung Pumpen: keine Antwort (oder: Zeitüberschreitung, fehlerhafte Antwort); ebenso Störung Rührer | die Pumpenansteuerung (PCA9685) oder der Schaltausgang des Rührers antwortet nicht oder falsch. Die Pumpen und der Rührer sind dabei **aus**; die Buchführung des Bechers stimmt | kein Not-Aus nötig. Kabel, Stecker und Versorgung prüfen (`docs/installation.md`, Fehlersuche), dann quittieren |
| Quittieren ist noch nicht möglich: Störung Pumpen: keine Antwort. (oder eine andere Komponente und Art) | beim Quittieren liess sich die genannte Pumpe oder der Rührer noch nicht wieder in Betrieb nehmen. Sie sind aus | Ursache weiter suchen, dann erneut quittieren |
| Quittieren ist noch nicht möglich. Die Pumpen lassen sich nicht sicher abschalten. ... (oder «Der Rührer ...») | Quittieren wurde abgelehnt, weil die Pumpen oder der Rührer sich noch immer nicht abschalten lassen | Not-Aus gedrückt lassen, Ursache weiter suchen; erst nach der Behebung wieder quittieren |
| Störung Not-Aus-Eingang | der Eingang ist nicht lesbar | Gerät neu starten; bleibt es, Verkabelung prüfen |
| Störung: Verbindung zum Dashboard verloren | während eines Ablaufs länger als 5 s kein Dashboard verbunden | Laptop wieder mit dem WLAN `kleX` verbinden, Dashboard öffnen, quittieren |
| Störung: Interner Fehler der Steuerung | ein unerwarteter Fehler in der Software, auch einer, der beim Behandeln einer anderen Störung auftritt. Das Gerät hält auch dann sicher an: Pumpen und Rührer aus, Zustand Abbruch | quittieren; das Gerät bleibt bedienbar. Zeitpunkt notieren und die Meldungen sichern (Abschnitt 10) |
| Vorgang durch Neustart unterbrochen | das Gerät wurde während eines Vorgangs ausgeschaltet | nichts; nur ein Eintrag im Protokoll |

### Ausgang lässt sich nicht abschalten

Der schlimmste Fall: Eine Pumpe oder der Rührer läuft womöglich weiter, obwohl die Software abgeschaltet hat. Das Gerät meldet das nur, wenn der Treiber das Abschalten versucht hat und es nicht bestätigen konnte, zum Beispiel weil die Verbindung zur Pumpenansteuerung mitten in einem Lauf abreisst oder ein Relais klemmt. Eine Pumpe, die schlicht nicht antwortet, ist dagegen aus und eine gewöhnliche Störung (Tabelle oben). Dann kann nur der Not-Aus helfen, weil er die Versorgung trennt. Das Gerät zeigt die Meldung rot in jeder Ansicht und auf dem Statusdisplay, bleibt im Zustand Abbruch und nimmt keinen anderen Befehl an.

1. **Sofort den Not-Aus drücken und gedrückt lassen.** Er bleibt gedrückt, bis der Fehler behoben ist. Wird er zu früh entriegelt, läuft die Pumpe oder der Rührer wieder an.
2. **Die Versorgung trennen**: Netzteil der Pumpen ausschalten oder ausstecken. Erst dann an Kabeln und Bauteilen arbeiten.
3. **Ursache suchen**: Kabel und Stecker der Pumpenansteuerung (PCA9685, I2C) und des Relais prüfen, `docs/installation.md`, Abschnitt Fehlersuche.
4. **Becher verwerfen**, wenn die Meldung die Pumpen nennt: Was nach dem gescheiterten Abschalten noch gefördert wurde, ist unbekannt. Die Mengen im Protokoll gelten nur noch als Untergrenze.
5. Erst nach der Behebung: Versorgung wieder einschalten, Not-Aus entriegeln und **«Quittieren»**. Das Gerät prüft Pumpen und Rührer dabei neu. Lässt sich einer noch immer nicht in Betrieb nehmen, lehnt es mit «Quittieren ist noch nicht möglich. ...» ab und bleibt im Abbruch; dann zurück zu Schritt 1.

Nur diese eine Art Störung («lässt sich nicht abschalten») bringt die Aufforderung zum Not-Aus und den Hinweis, den Becher zu verwerfen (`docs/abweichungen.md`, A46).

Keine Störungen, aber Hinweise des Geräts:

| Hinweis | Bedeutung |
|---|---|
| Die Referenzkarte ist nicht auswertbar: die geladene Referenz ist eine Liste einzelner Farbfelder ohne Raster, bitte die Kamerakalibrierung mit Einzelfeldern verwenden. | die Referenz ist ein Farbfächer; nur die Kalibrierung «Mit Farbfächer (Einzelfelder)» ist möglich (`docs/kalibrierung.md`, Abschnitt 2) |
| Zielfarbe nicht erreichbar | Abschnitt 4, Schritt 3 |
| Kein Gegenstand erkannt | Fotobox leer, oder der Gegenstand hat die Farbe des Bodens |
| Das Weissbild ist nicht brauchbar; Das Farbfeld ist nicht auswertbar; Die Kalibrierung lässt sich nicht berechnen; Die Referenzkarte ist nicht auswertbar | Hinweise der Kamerakalibrierung: `docs/kalibrierung.md`, Abschnitt 2 |
| Das Modell wurde nicht neu erstellt: zu wenig Datenpunkte | zuerst Datenpunkte erfassen |
| Gespeicherte Kalibrierung ist ungültig, bitte neu kalibrieren | die Kalibrierung stammt von einer älteren Softwareversion |
| «Kamera nicht kalibriert» oder «Sensor nicht kalibriert» unter einer gesperrten Schaltfläche | die Kalibrierung dazu fehlt: Erfassen braucht die Kamera, Mischen, Datenerfassung und Selbsttest brauchen den Sensor |
| Eine Komponente antwortet nicht (gelbe Meldung oben) | beim Einschalten oder Quittieren fehlte eine Komponente; Abschnitt 9 unten |
| Erkannte Farben sind viel zu dunkel oder falsch | Beleuchtung der Fotobox aus oder verändert, Tür offen; das Gerät meldet das nicht als Störung |

Meldet das Gerät schon beim Einschalten eine Störung, startet es trotzdem und zeigt sie im Dashboard. Ein Ablauf, der die gestörte Komponente braucht, endet mit dieser Störung, bevor eine Pumpe läuft. Nach dem Beheben quittieren.

Das Display kann keine Störung melden: Bleibt es dunkel, während das Dashboard arbeitet, Kabel des Displays prüfen.

## 10. Protokoll, Export und Datensicherung

**Protokoll.** Die Ansicht Protokoll zeigt die Vorgänge (neueste zuerst; eine Zeile antippen zeigt ihre Durchgänge) und die Ereignisse. Jeder Vorgang wird mit Zeitstempel, Zielfarbe, Rezept, den dosierten Mengen und dem Messwert jedes Durchgangs, Delta E und Ergebnis oder Abbruchgrund gespeichert. Abbruch, Not-Aus, Störung und Quittieren stehen im Ereignisprotokoll. Alles liegt lokal auf dem Gerät in `data/klex.sqlite3`.

**Export als CSV (F45).** Ansicht Protokoll, Abschnitt Export: «Vorgänge mit Durchgängen» (eine Zeile je Durchgang), «Datenpunkte», «Ereignisse». Bei einem aufgeklappten Vorgang gibt es «Diesen Vorgang als CSV». Die Dateien haben den Strichpunkt als Trennzeichen und den Punkt als Dezimalzeichen und öffnen sich in einer Tabellenkalkulation. Der Browser speichert sie auf dem Laptop.

**Datensicherung (Q05).** Das Gerät sichert jeden Tag (und zehn Minuten nach jedem Einschalten) die Datenbank (Kalibrierungen, Datenpunkte, Vorgänge, Ereignisse), Modelle, Einstellungen und die Meldungen der Software in ein Archiv unter `~/klex-backup/` auf dem Pi. Die letzten 30 Archive bleiben erhalten. Das Gerät hat kein Internet: Die Kopie in den Projektordner und ins GitHub-Repository macht das Team.

| Aufgabe | Befehl |
|---|---|
| Sicherungen auf den Laptop holen (Laptop im WLAN `kleX`) | `scp -r <Benutzer>@10.42.0.1:klex-backup ./` |
| Sofort sichern (am Pi, über SSH) | `./deploy/backup.sh` |
| Auf einen USB-Stick sichern | `./deploy/backup.sh /media/<Benutzer>/<Stick>/klex` |

Nach jeder Kalibrier- oder Testsitzung sichern und das Archiv in den Projektordner legen. Zurückspielen: `docs/installation.md`, Abschnitt Datensicherung.

**Testprotokoll.** Die Einträge des Protokollprogramms liegen in `data/protokoll/` und sind Teil der täglichen Sicherung.

## 11. Ausschalten

1. Warten, bis das Gerät im Leerlauf oder im Zustand Fertig ist. Becher entnehmen.
2. Wenn ein Laptop verbunden ist: den Pi sauber herunterfahren (`ssh <Benutzer>@10.42.0.1 sudo poweroff`) und warten, bis die grüne Leuchte des Pi aus ist.
3. Netzteile ausschalten.

Wird das Gerät ohne Herunterfahren ausgeschaltet, gehen keine gespeicherten Daten verloren; ein laufender Vorgang gilt danach als unterbrochen. Auf Dauer schont das saubere Herunterfahren die SD-Karte.

## 12. Wartung der Software

| Aufgabe | Wie |
|---|---|
| Zustand der Software | `systemctl status klex` (am Pi, über SSH) |
| Meldungen mitlesen | `journalctl -u klex -f` |
| Software neu starten | `sudo systemctl restart klex` |
| Einstellung ändern | Wert in `data/klex.toml` eintragen, Software neu starten. Ein Tippfehler im Namen wird beim Start als Fehler gemeldet |
| Software aktualisieren | Pi ins Internet bringen, `git pull && ./deploy/install.sh && sudo systemctl restart klex` (`docs/installation.md`) |
| Neu kalibrieren | `docs/kalibrierung.md`, Tabelle «Wann neu kalibrieren?» |

Nach jeder Änderung an Kamera, Beleuchtung, Sensor, Becher, Flüssigkeiten oder Schläuchen gilt die Tabelle «Wann neu kalibrieren?». Ohne passende Kalibrierung mischt das Gerät weiter, aber falsch, und es merkt das nicht.
