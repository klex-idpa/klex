# Abweichungen vom Pflichtenheft und Stand der Anforderungen

Für das Projektjournal: wo die Software vom Pflichtenheft (v1.1) abweicht oder es auslegt, jeweils mit dem Grund. Dazu die eigenen Annahmen, was nicht gebaut ist, was am echten Gerät noch nicht geprüft ist, und der Stand jeder Anforderung.

Stand: Alle Aussagen gelten für den Code im Repository. Geprüft ist bisher gegen das simulierte Gerät und gegen nachgebildete Hardware. Am Raspberry Pi des Teams sind bestätigt: das System (Raspberry Pi 5 Model B Rev 1.1, Debian 13, Python 3.13.5), die Installation mit `deploy/install.sh` (Python-Umgebung auf dem System-Python mit allen Treiberbibliotheken, Dienst und Sicherung eingerichtet, I2C und SPI an) und ein erstes Archiv der Sicherung. Sensoren, Aktoren und Kamera waren noch nicht angeschlossen; der I2C-Bus war leer. Die Befehle dazu stehen in `docs/installation.md`, Abschnitt 8.

## 1. Abweichungen und Auslegungen

### Mischmodell und Optimierer

| Nr. | Pflichtenheft | Umsetzung | Grund |
|---|---|---|---|
| A1 | Das Modell sagt die Farbe aus den **Anteilen** der fünf Flüssigkeiten vorher (F20, Formel Kapitel 4.2). | Die Eingabe des Modells ist der **Becherinhalt in ml**. Das Modell kann «Farbe nach Anteilen» und «Farbe nach Menge im Lichtweg» darstellen; welche gilt, entscheidet die Anpassung an die Messdaten. | Der Sensor blickt von oben durch die Flüssigkeit auf den weissen Becherboden. Hängt die Farbe von der Menge Farbstoff im Lichtweg ab, hellt Wasser nicht auf, und ein Modell nur aus Anteilen wäre falsch. Das ist vor den Mischversuchen nicht bekannt. Die Form des Pflichtenhefts ist als Sonderfall enthalten. |
| A2 | Zwei Varianten: neuronales Netz und lineares Absorptionsmodell (F24). Die Reihenfolge legt das Netz als erste Variante nahe. | Das **Absorptionsmodell ist die Hauptvariante**, das Netz der Vergleich. Im Betrieb läuft weiterhin die Variante mit dem kleineren mittleren Delta E auf den Prüfdaten, wie F24 es verlangt. | Mit rund 50 Datenpunkten ist ein physikalisches Modell mit wenigen Koeffizienten im Vorteil. Im Simulator ist es auf den Prüfdaten vier- bis zehnmal genauer als das Netz. Ohne Messdaten startet die Software mit einem Absorptionsmodell aus geschätzten Koeffizienten. |
| A3 | Netz: fünf Anteile auf drei CIELAB-Werte (F24). | Eingaben sind fünf Anteile **und** fünf Mengen; fünf Netze mit verschiedenen Startwerten werden gemittelt. | Folge von A1. Die Mittelung macht das Ergebnis bei wenigen Punkten weniger zufällig. |
| A4 | Vor dem Start die «erwartete Abweichung» anzeigen; über Delta E 10 gilt die Farbe als nicht erreichbar (F22). | Die erwartete Abweichung ist das kleinste Delta E zur **echten Zielfarbe**, das das Modell mit irgendeiner Mischung erreicht, nicht die Abweichung der aufgehellten Erstmischung. | Die Erstmischung wird absichtlich heller gerechnet (F23). Ihre Abweichung enthielte diese Aufhellung und würde erreichbare Farben als schlecht ausweisen. Erreichbarkeit ist eine Eigenschaft der Zielfarbe. |
| A5 | Nachdosierung: $`\Delta V^{*} = \arg\min \Delta E_{00}\left(f\left(\frac{V + \Delta V}{\sum_i (V_i + \Delta V_i)}\right), \text{Ziel}\right)`$ (Kapitel 4.2). | Zusätzlich wird die **Lücke zwischen Messung und Vorhersage** des aktuellen Bechers auf die Vorhersage nach der Zugabe übertragen, und ein kleiner Term bevorzugt die kleinere von zwei gleich guten Zugaben. | Ohne die Lücke würde der Kreislauf gegen das Modell korrigieren und nicht gegen die Messung. Der Volumenterm lässt Platz für spätere Durchgänge (F32). |
| A6 | Keine negativen Anteile, Summe 100 % (F21). | Zusätzlich: Eine Flüssigkeit wird weggelassen oder mit mindestens 0,2 ml dosiert; Flüssigkeiten, die fast nichts beitragen, werden weggelassen. | Eine Peristaltikpumpe fördert sehr kleine Mengen nicht reproduzierbar, und jeder Pumpenlauf hat einen eigenen Fehler. |
| A7 | Ende, «wenn eine Verbesserung nur durch Entnahme möglich wäre» (F44). | Ende, wenn keine Zugabe das erwartete Delta E um mindestens 0,2 verbessert. | Das Pflichtenheft nennt kein Mass. Ohne Schwelle würde der Kreislauf Volumen für Verbesserungen unterhalb der Messgenauigkeit verbrauchen. |
| A8 | Ende bei maximaler Gesamtzeit (F44). | Ein Durchgang, der laut Schätzung nicht mehr in die Zeit passt, wird **nicht begonnen**. | Sonst endete der Vorgang erst nach der Grenze statt an ihr (Q01: «garantiert innerhalb»). |

### Farberkennung und Kalibrierung

| Nr. | Pflichtenheft | Umsetzung | Grund |
|---|---|---|---|
| A9 | Kamera: Korrekturmatrix Kamerawerte nach CIELAB (F11). | Kennlinie (gamma), Randabfall und eine Matrix 3×3 nach XYZ werden gemeinsam angepasst, danach Umrechnung nach CIELAB. | CIELAB ist nicht linear in den Kamerawerten; eine Matrix allein direkt nach CIELAB passt schlecht. Der Randabfall senkt die Abweichung im Simulator um rund ein Drittel. |
| A10 | Sensor: Korrekturmatrix Sensorkanäle nach CIELAB (F41). | Normierung mit Dunkel- und Weisswert, Matrix 3×8 nach XYZ, danach CIELAB. Zwei Stufen der Ausgleichsrechnung mit leichter Bindung an einen idealen Sensor. Clear und NIR werden gemessen, aber nicht für die Farbe verwendet. | Gleicher Grund wie A9. Die Bindung hält die Matrix auch mit wenigen Feldern bestimmt. |
| A11 | Kein Weisspunkt festgelegt. | Überall D65, 2-Grad-Normalbeobachter. Werte einer Referenz für D50 lassen sich einmal umrechnen; für den Beobachter gilt A42. | D65 ist der Weisspunkt von sRGB; die Eingabe als Hex oder RGB (F13) braucht so keine Farbanpassung. |
| A12 | Drei bis fünf dominante Farben (F12). | «Drei bis fünf» gilt nur als obere Grenze: höchstens fünf (`vision.max_colours`), eine untere Grenze gibt es nicht. Ein einfarbiger Gegenstand ergibt eine Farbe, ein zweifarbiger zwei; eine leere Fotobox ergibt keine und führt mit einem Hinweis zurück in den Leerlauf. Die frühere Einstellung `vision.min_colours` wurde nie ausgewertet und ist entfernt. | Drei Farben zu erzwingen hiesse, eine Farbe künstlich zu teilen. |
| A13 | Pumpenkalibrierung: Pumpe läuft «feste Zeit», Software berechnet die Fördermenge (F53). | Lange und kurze Läufe wechseln sich ab (20 s und 5 s); aus allen Läufen werden Fördermenge **und** Nachlauf berechnet. | F31 verlangt die Fördermenge «inklusive Nachlauf». Erst zwei verschiedene Laufzeiten trennen die beiden. |
| A14 | Karte «unter Fotobox-Beleuchtung aufnehmen» (F11). | Die Referenz muss an einem festen, eingestellten Ort liegen: ein einzelnes Farbfeld am Messort (`vision.patch_region`), eine Rasterkarte in `vision.card_region`. Es gibt keine automatische Erkennung. | Die Karte hat in der Fotobox ohnehin einen festen Platz; eine Erkennung wäre eine Fehlerquelle mehr. |
| A41 | Referenzfarbkarte, für deren Felder der Hersteller CIELAB-Werte angibt (F11). | Die Referenz ist ein **RAL-Farbfächer** für Maler mit einzelnen Streifen, von der Schule geliehen. Die Kamera wird Feld um Feld kalibriert (ein Bild pro Farbfeld an einem festen Messort, davor ein Weissbild der leeren Fotobox), der Sensor danach mit denselben Streifen. Die Kalibrierung mit einem Bild einer Rasterkarte bleibt als zweiter Weg erhalten. Produkt des Fächers und Quelle seiner CIELAB-Werte: noch offen, wird in `docs/kalibrierung.md` eingetragen. | Der Fächer ist vorhanden, eine Karte mit Herstellerwerten hätte gekauft werden müssen. Ein Fächer hat kein Raster, das ein einzelnes Bild zeigen könnte. |
| A42 | Kamera und Sensor auf derselben CIELAB-Skala (F11, F41); Zielfarbe auch als Hex, RGB oder CIELAB (F13). | RAL-Werte gelten für D65 und in der Regel den **10-Grad-Beobachter**. kleX rechnet mit D65 und dem **2-Grad-Beobachter**. Die Werte werden so eingetragen, wie die Quelle sie nennt. Folge: Erfassen mit der Kamera und Messen mit dem Sensor bleiben untereinander stimmig (beide lernen vom selben Fächer). Eine direkt eingegebene Zielfarbe liegt dagegen auf der Skala des 2-Grad-Beobachters und damit leicht neben der Skala des Fächers. | Zwischen den beiden Beobachtern lässt sich nur mit den Spektren der Farbfelder umrechnen, und die liegen nicht vor. Die Grösse des Unterschieds ist nicht gemessen; sie hängt von der Farbe ab. |
| A43 | Bekannte Werte der Referenz (F11, F41). | Die Sollwerte sind Nennwerte. Gedruckte Farbfelder weichen etwas davon ab und bleichen mit den Jahren aus; ein glänzender Fächer spiegelt die Beleuchtung. Die Software prüft jedes Feld auf «einfarbig» (ein Glanzlicht fällt so auf), zeigt nach der Kalibrierung die Abweichung jedes Felds und lässt einzelne Felder wiederholen oder entfernen. Leuchtfarben und Metallic-Töne werden nicht verwendet. | Der Zustand des geliehenen Fächers ist nicht bekannt. Eine Abweichung der Referenz verschiebt Kamera und Sensor gemeinsam; sie schadet dem Mischen weniger als der absoluten Farbtreue. |

### Abläufe und Sicherheit

| Nr. | Pflichtenheft | Umsetzung | Grund |
|---|---|---|---|
| A15 | Feste Zustandsfolge (F03). | Dieselben elf Zustände. Zusätzliche Wege für die geführten Abläufe: Leerlauf nach Dosieren und Messen und zurück (Einzelschritte von Datenerfassung und Kalibrierung), Leerlauf direkt nach Rezept (Zielfarbe eingeben, F13), Rezept und Auswahl zurück nach Erfassen. | Datenerfassung und Kalibrierung dosieren und messen auch, ohne einen ganzen Mischvorgang zu durchlaufen. Neue Zustände dafür wären eine grössere Abweichung gewesen. Pumpen laufen weiterhin nur in Dosieren, der Rührer nur in Rühren. |
| A16 | Abbruch jederzeit über das Dashboard (F05); Abbruch nur durch Quittieren verlassen (Kapitel 4.2). | Arbeitet ein Ablauf: sofortiger Halt, Zustand Abbruch, Quittieren nötig. Wartet das Gerät nur auf den Benutzer (Auswahl, Rezept, zwischen zwei Zielfarben des Selbsttests): direkt zurück in den Leerlauf. Beides wird protokolliert. | Solange nichts läuft, gibt es nichts zu sichern und nichts zu quittieren. |
| A17 | Störung «Verbindungsabbruch zum Dashboard» (F63). | Überwacht wird nur, **während ein Ablauf arbeitet**: länger als 5 s ohne Lebenszeichen ist dann eine Störung. Im Leerlauf hat ein geschlossener Browser keine Folgen. | Ohne laufenden Ablauf bewegt sich nichts; ein Abbruch wäre nur lästig. |
| A18 | Störungen führen zu einem sicheren Halt (F63). | Fehlt eine Komponente schon beim Start, startet die Software trotzdem und zeigt die Störung an. Ein Ablauf, der die Komponente braucht, endet mit ihrer Störung, bevor eine Pumpe läuft. | Ohne Kamera lässt sich noch mit eingegebener Zielfarbe mischen, und die Fehlersuche braucht ein laufendes Dashboard. |
| A46 | Störungen führen zu einem sicheren Halt der Aktoren (F63); Not-Aus (F60 bis F62). | Lässt sich eine Pumpe oder der Rührer womöglich nicht abschalten, bleibt das Gerät im Abbruch, fordert auf, den Not-Aus gedrückt zu halten, markiert den Becherinhalt bei den Pumpen als unbekannt und lehnt das Quittieren ab, bis sich der Aktor wieder sicher in Betrieb nehmen lässt. Als «nicht sicher aus» gilt genau die Störungsart `stuck`: Der Treiber hat abzuschalten versucht und konnte es nicht bestätigen. Eine Pumpe oder ein Rührer, die fehlen oder fehlerhaft antworten, sind aus: gewöhnliche Störung ohne Aufforderung zum Not-Aus; Quittieren wird abgelehnt, bis sie sich wieder in Betrieb nehmen lassen. | F62 sieht nach dem Entriegeln nur das Quittieren vor. Bei einem Ausgang, der weiterläuft, wäre das gefährlich: Der Aktor liefe nach dem Entriegeln wieder an. Der Benutzer muss deshalb wissen, dass der Not-Aus gedrückt bleiben muss, und der Becherinhalt ist nicht mehr bekannt. Am Gerät nachgestellt ist der Fall nur im Simulator. |
| A19 | Not-Aus-Kontakt an GPIO (F60). | Taster DFRobot FIT0156 mit zwei Kontaktblöcken; welcher öffnet und welcher schliesst, wird vor dem Anschliessen mit dem Multimeter bestimmt. Der Meldekontakt muss ein **Öffner** nach Masse sein (die Polung ist eine Einstellung, der Öffner die sichere Wahl). Der Eingang wird alle 10 ms abgefragt, ein Wechsel gilt nach drei gleichen Abfragen. | Ein abgerissenes Kabel liest sich so als «gedrückt». Die Abfrage kann kein Ereignis verlieren; die Reaktion der Software liegt bei etwa 30 ms, die Trennung der Versorgung macht ohnehin die Hardware. |
| A20 | Statusdisplay zeigt Zustand, Durchgang, Delta E, bei Abbruch oder Störung den Grund (F04). | Zusätzlich zeigt es im Zustand Fertig den Grund des Endes (zum Beispiel «Zielfarbe erreicht»). | Ohne Laptop ist sonst nicht zu sehen, wie der Vorgang ausging. |
| A21 | Selbsttest: Felder der Referenzkarte im erreichbaren Farbraum (F52). | Gewählt werden die erreichbaren Felder mit der kleinsten erwarteten Abweichung, jedes Mal dieselben. | So bleiben Selbsttests untereinander vergleichbar. |
| A22 | Datenerfassung: «vorgegebene oder zufällige Rezepte» (F51). | Standard ist ein Erfassungsplan (10 Becher, je 5 Zugaben, verschieden voll, einzelne Zugaben nur Wasser). Zufällige und eigene Zugaben sind möglich. | Nur verschieden volle Becher und Wasserzugaben zeigen, welches Verhalten aus A1 gilt. |
| A23 | Jeder Korrekturdurchgang liefert einen Datenpunkt (Risikotabelle 7.3). | Jeder gemessene Durchgang wird als Datenpunkt gespeichert. Das Modell wird aber nur auf Befehl neu erstellt, nie während eines Vorgangs. | Ein Modell, das sich mitten im Vorgang ändert, wäre nicht nachvollziehbar. |

### Plattform und Betrieb

| Nr. | Pflichtenheft | Umsetzung | Grund |
|---|---|---|---|
| A24 | Python auf Raspberry Pi OS. | Entwickelt und geprüft mit Python 3.12 und 3.13. Auf dem Pi läuft **Python 3.13**, die Version des aktuellen Raspberry Pi OS (Debian 13). Das Repository legt keine Version fest (keine Datei `.python-version` mehr): Die Umgebung des Geräts baut `deploy/python-env.sh` auf dem Python des Systems. | picamera2 ist an die Python-Version des Systems gebunden und lässt sich nicht getrennt installieren. Mit der früheren Festlegung auf 3.12 hätte uv die Umgebung auf dem Pi ohne die Systempakete neu gebaut, und die Kamera-Bibliothek hätte gefehlt. Die automatische Prüfung läuft deshalb mit beiden Versionen und baut zusätzlich die Umgebung des Geräts (Aufgabe `device-env`). |
| A25 | Bibliotheken: picamera2, OpenCV, NumPy, SciPy, scikit-learn, colour-science, FastAPI, SQLite. | Zusätzlich smbus2 (I2C), gpiozero und lgpio (GPIO), spidev (SPI), uvicorn und websockets (Webserver und Live-Verbindung), im Dashboard React und die Schrift Instrument Sans. | Ohne die Treiberbibliotheken sind PCA9685, AS7341, Not-Aus, Rührer und Display auf dem Pi nicht ansprechbar. FastAPI braucht uvicorn, um zu laufen, und websockets für die Live-Statusverbindung. Vollständige Liste mit Lizenz in `docs/softwarebeschreibung.md`, Abschnitt 10. |
| A26 | Fünf Module (Kapitel 4.2). | Fünf Module und ein sechstes Paket `klex/protokoll` für das Testprotokoll. | Das Protokollprogramm gehört zu keinem der fünf und soll von ihnen getrennt bleiben. |
| A27 | Sicherung «im Projektordner und im GitHub-Repository» (Q05). | Der Pi sichert täglich in ein lokales Archiv. Die Kopie in Projektordner und GitHub macht das Team von Hand. | Der Pi hat im Betrieb kein Internet (eigenes WLAN, F02). |
| A28 | Start als Dienst (Q04); kein automatischer Wiederanlauf (F62). | Der Dienst startet die Software nach einem Absturz neu. Das ist kein Wiederanlauf eines Vorgangs: Die Software beginnt immer im Leerlauf mit allen Aktoren aus und schliesst einen unterbrochenen Vorgang als Störung ab. | Ein Gerät ohne Bildschirm muss nach einem Softwarefehler wieder erreichbar sein. |
| A29 | Fünfter Kanal Wasser oder Weiss (Entscheid bei M3). | Die Software rechnet mit Wasser (Kanal 5, Name und Beschriftung in `channels`). | Für den Versuchsaufbau ist Wasser vorgesehen. Für Weiss ändern sich nur Beschriftung, Kalibrierung und Datenpunkte, kein Code. |
| A35 | Dashboard mit vier Ansichten (Kapitel 4.2). | Vier Ansichten. Läuft die Software gegen den Simulator, zeigt das Dashboard zusätzlich ein **Simulator-Feld** (gestrichelt umrandet, «nicht Teil des Geräts»): Not-Aus, Becher, Fotobox, Sensor, Störungen von Hand auslösen. | Ohne Hardware muss jemand die Handgriffe machen, die am Gerät eine Person macht. Mit dem echten Gerät gibt es weder das Feld noch seine Adressen. |
| A36 | Dashboard im Browser des Laptops (F02). | Das Dashboard ist eine eigene Anwendung in TypeScript (React). Die gebaute Fassung liegt im Repository und wird vom Pi ausgeliefert, samt Schrift. | Der Pi hat im Betrieb kein Internet; nichts darf von aussen geladen werden. |
| A37 | Feste Adresse im eigenen WLAN (F02). | `http://10.42.0.1`, Port 80, vom Dienst gesetzt. Von Hand gestartet lauscht die Software auf Port 8000. | Eine Adresse ohne Portangabe ist am einfachsten einzutippen. Am Pi noch zu bestätigen. |
| A38 | Beleuchtung der Fotobox (F01, F11). | Die Software schaltet und prüft die Beleuchtung nicht. Sie nimmt an, dass das Licht mit der Versorgung an ist und gleich bleibt. | Im Pflichtenheft ist kein Schaltausgang dafür vorgesehen. Ein ausgeschaltetes Licht zeigt sich nur als dunkles Bild, nicht als Störung; die Bedienungsanleitung verlangt die Kontrolle vor dem Erfassen. |
| A44 | Beleuchtung der Fotobox: LED mit hohem CRI (Kostenliste, Kapitel 6). | Ein **LED-Streifen für 5 V mit USB-Stecker**, neutralweiss, dimmbar, **ohne Angabe des CRI**, an einem USB-Anschluss des Pi, nicht hinter dem Not-Aus. Betrieb mit voller Helligkeit. | Das Bauteil ist günstig und braucht keine eigene Versorgung. Folge: Farben, die das Licht schlecht wiedergibt, unterscheidet die Kamera schlechter, und eine Kalibrierung gilt nur für genau dieses Licht in dieser Helligkeit (Q02). Ob es genügt, zeigen der Restfehler der Kamerakalibrierung und T04 am Gerät. Zu bestätigen: dass der Streifen nach dem Einschalten von selbst wieder voll leuchtet. Licht ist kein Aktor im Sinn von F60; es darf bei Not-Aus an bleiben. |
| A39 | Rührer schaltbar (F33); Teileliste (Kapitel 6). | Ein **Relaismodul** (DFRobot Gravity DFR0251) schaltet den Rührer (Mini-Magnetrührer MIN-1, 5 V, 1 A, mit Drehknopf), Schaltsignal an GPIO 17, ein mit HIGH. Das Modul steht nicht in der Teileliste des Pflichtenhefts und kommt dazu. Verhalten am Gerät noch zu bestätigen. | Das Pflichtenheft nennt die Rührplatte «schaltbar», aber kein Bauteil dafür; der Pi kann sie nicht direkt schalten. Das Modul muss mit HIGH einschalten, einen Pull-down am Eingang haben und beim Einschalten aus sein (laut Hersteller erfüllt): Solange der Pi hochfährt, ist der Pin nicht gesetzt. Viele günstige Relaisplatinen schalten mit LOW ein, der Rührer würde dann beim Einschalten laufen (F06). |

### Tests (Kapitel 8)

| Nr. | Pflichtenheft | Umsetzung im Protokollprogramm | Grund |
|---|---|---|---|
| A30 | T02: «Gerät neu starten und beobachten». | Das Programm startet die **Software** neu. Das Aus- und Einschalten der Versorgung wird von Hand geprüft und im Eintrag ergänzt. | Ein Programm auf dem Pi kann den Pi nicht aus- und wieder einschalten und danach weiterlaufen. |
| A31 | T03: fünfmal 20 ml dosieren. | Die Läufe gehen über den Ablauf der Pumpenkalibrierung, ohne zu speichern. | Die Flüssigkeit geht in den Messzylinder und darf nicht in den Becherinhalt gebucht werden. |
| A32 | T08: «eine Zielfarbe vorgeben, bei der die Grenzen greifen». | Eine erreichbare Farbe wird mit einem Grenzwert von Delta E 0,02 gemischt, den keine Mischung erfüllt. | So greift mit Sicherheit eine Grenze, unabhängig von den Flüssigkeiten. Der Wert steht im Eintrag. |
| A33 | T12: Kamera «während eines Vorgangs» abstecken. | Am Gerät wird mit abgesteckter Kamera **gestartet** und dann erfasst. Das Abstecken im Betrieb prüft nur der Simulator. | Das Flachbandkabel der Kamera darf nicht unter Spannung gezogen werden. |
| A34 | T05, T09: Mischung mehrfach messen, vor und nach zusätzlichem Rühren. | Eigener Befehl «Nur messen» in der Datenerfassung, der nichts dosiert und nichts speichert. | Sonst entstünden doppelte Datenpunkte desselben Bechers. |
| A40 | T13: Zustandsänderungen innerhalb einer Sekunde sichtbar. | Das Programm misst auf dem Gerät selbst, wie lange eine Statusmeldung von der Steuerung bis zu einem Anschluss des Dashboards braucht. Den Weg über das WLAN beurteilt die Person. Für T13 und den Schritt «Dashboard getrennt» von T12 liefert das Protokollprogramm das Dashboard selbst aus (Port 8000). | Die Zeit im Browser des Laptops kann ein Programm auf dem Pi nicht messen. Der Dienst muss angehalten sein, weil nur ein Programm die Hardware halten kann. |
| A47 | Kapitel 9.1: Die Softwarebeschreibung liegt als README im GitHub-Repository. | Sie liegt als `docs/softwarebeschreibung.md` im Repository. Das README enthält nur noch Einstieg, Schnellstart und die Liste der Dokumente mit Links. | Das README war mit über 400 Zeilen als Einstieg zu lang. Inhalt und Ablage im Repository bleiben gleich, das Dokument wird unverändert in die Produktdokumentation übernommen. |

## 2. Eigene Annahmen

Diese Werte stehen nicht im Pflichtenheft. Alle liegen in `klex/config.py` und lassen sich in `data/klex.toml` ändern. Sie sind im Simulator gewählt und am Gerät zu prüfen.

| Einstellung | Wert | Bedeutung |
|---|---|---|
| `mixing.min_dose_ml` | 0,2 ml | kleinere Mengen werden nicht dosiert |
| `mixing.min_improvement_delta_e` | 0,2 | Mindestgewinn einer Korrektur (A7) |
| `mixing.volume_penalty_delta_e` | 2,0 | was das Füllen des ganzen Bechers in Delta E kosten darf (A5) |
| `mixing.optimizer_starts`, `optimizer_candidates` | 6, 2000 | Startpunkte der numerischen Suche |
| `dosing.nominal_flow_ml_per_s` | 1,0 ml/s | Fördermenge, solange keine Kalibrierung vorliegt |
| `dosing.calibration_run_s`, `calibration_short_run_s` | 20 s, 5 s | Laufzeiten der Pumpenkalibrierung (A13) |
| `dosing.max_run_s` | 150 s | längster einzelner Pumpenlauf |
| `dosing.pause_between_pumps_s` | 0,3 s | Pause zwischen zwei Pumpen |
| `stirring.stir_time_s`, `settle_time_s` | 10 s, 3 s | Rühr- und Beruhigungszeit (F33 nennt keine Zahl) |
| `stirring.extra_stir_time_s` | 10 s | zusätzliche Rührzeit in T09 |
| `sensor.timeout_s`, `camera.timeout_s` | 2 s, 3 s | ab wann eine fehlende Antwort eine Störung ist |
| `sensor.gain`, `atime`, `astep`, `led_current_ma` | 8, 29, 599, 12 mA | Einstellungen des AS7341 |
| `sensor.calibration_ridge` | 0,001 | Bindung der Sensormatrix an den idealen Sensor (A10) |
| `camera.*` (Belichtung, Verstärkung, Farbverstärkung, Fokus) | siehe Datei | Platzhalter, bis die Fotobox steht |
| `camera.repeat_patches`, `repeat_captures` | 6, 5 | Felder und Aufnahmen in T04 (Zahlen aus dem Testplan) |
| `vision.*` (ausser `max_colours`) | siehe Datei | Arbeitswerte der Bildverarbeitung: Messort eines Farbfelds (`patch_region`, am Gerät einzustellen), Lage einer Karte, Raster und Toleranz des Weissbilds, Glättung, Hintergrund, Zusammenlegen ähnlicher Farben |
| `control.camera_calibration_default` | `patches` | welche Kamerakalibrierung das Dashboard zuerst anbietet: einzelne Farbfelder oder Rasterkarte |
| `model.train_fraction` | 0,8 | Anteil der Datenpunkte für das Training (F20 nennt keine Zahl) |
| `model.split_seed`, `min_data_points` | 0, 10 | Aufteilung und Mindestzahl der Datenpunkte |
| `model.mlp_hidden_units`, `mlp_alpha` | 12, 0,01 | Grösse und Dämpfung des Netzes |
| `api.host`, `api.port` | alle Schnittstellen, 8000 | wo der Webserver lauscht; der Dienst auf dem Pi setzt Port 80 (A37) |
| `api.heartbeat_interval_s` | 1 s | Abstand der Lebenszeichen des Dashboards |
| `api.csv_delimiter` | Strichpunkt | Trennzeichen der CSV-Exporte |
| `api.sim_default_speed`, `max_page_size` | 8, 500 | Geschwindigkeit des Simulators vor dem Browser, längste Liste einer Antwort |
| `control.heartbeat_timeout_s` | 5 s | längste Pause des Dashboards während eines Ablaufs (A17) |
| `control.watchdog_interval_s`, `poll_interval_s`, `measure_time_estimate_s` | 0,2 s, 0,5 s, 1 s | Takt der Überwachung, Schätzung der Messdauer |
| `control.data_capture_first_ml`, `data_capture_addition_ml` | 30 ml, 12 ml | Grösse zufälliger Zugaben in der Datenerfassung |
| `protokoll.*` | siehe Datei | Rezepte und Eingaben des Protokollprogramms; die Anzahlen stammen aus dem Testplan |
| `wiring.*` | siehe Datei | Adressen, Pins und Signalwerte; Annahmen, bis der Anschlussplan steht (`docs/installation.md`, Abschnitt 8) |

Im Code selbst stehen daneben einige feste Zahlen des Rechenverfahrens, die keine Einstellungen des Geräts sind (zum Beispiel die Schrittweite der numerischen Ableitung oder die fünf Netze der Mittelung). Sie sind an ihrer Stelle im Code begründet.

## 3. Nicht gebaut

| Was | Grund |
|---|---|
| Wägezelle als Rückfallebene der Dosierung (F34, Kann) | Kann-Anforderung; wird erst geprüft, wenn T03 am Gerät die Toleranz nicht erfüllt |
| Stabrührer (F35, Kann) | Kann-Anforderung |
| Automatische Reinigung | nicht Teil des Produkts (Kapitel 5.5) |
| Automatische Erkennung der Lage der Referenz (Karte oder Farbfeld) | A14 |
| Umrechnung der Referenzwerte vom 10-Grad- auf den 2-Grad-Beobachter | A42: ohne Spektren nicht möglich |
| Automatische Kopie der Sicherung nach GitHub | A27 |
| Schalten und Überwachen der Beleuchtung der Fotobox | A38 |
| Herunterfahren des Pi aus dem Dashboard | nicht verlangt; Ausschalten siehe `docs/bedienung.md`, Abschnitt 11 |
| Bedienung am Statusdisplay | F04 schliesst sie aus |

## 4. Gebaut, aber am echten Gerät noch nicht geprüft

- **Alle echten Treiber** (`klex/hal/real`): Pumpen am PCA9685, Rührer, AS7341, Kamera, Display, Not-Aus. Sie sind nach Datenblatt geschrieben und gegen nachgebildete Busse und Pins getestet. Die Liste der Punkte, die am Gerät zu bestätigen sind, steht in `docs/installation.md`, Abschnitt 8.
- **Installation und Betrieb**: `deploy/install.sh`, der Dienst, das WLAN des Geräts (`deploy/wlan-ap.sh`), das Dashboard unter `http://10.42.0.1` auf Port 80, die Datensicherung.
- **Das Dashboard über das WLAN**: Geprüft ist es im Browser am Entwicklungsrechner gegen den Simulator. Verzögerung und Lebenszeichen über das WLAN des Pi zeigt erst T13 am Gerät.
- **Der Rührer.** Gewählt, aber noch nicht geliefert: Mini-Magnetrührer MIN-1 mit Rührfisch 6 x 30 mm, geschaltet vom Relaismodul DFR0251 (A39). Zu bestätigen: dass das Relais mit 3,3 V anzieht, dass der Rührer beim Hochfahren aus bleibt und dass er von selbst mit derselben Drehzahl wieder anläuft, wenn die 5 V zurückkommen. Rühr- und Beruhigungszeit sind Annahmen und werden aus den gemessenen Anlauf- und Auslaufzeiten gesetzt.
- **Not-Aus FIT0156 und Display DFR0649.** Gewählt, noch nicht geliefert. Die Standardwerte der Software passen zu den Angaben der Hersteller; geprüft ist nichts davon.
- **Die Optik des Bechers.** Ob Wasser die gemessene Farbe aufhellt, zeigt erst die Datenerfassung am Gerät (A1). Die Software ist für beide Fälle im Simulator geprüft.
- **Alle Grenzwerte und Zeiten.** Die Messwerte der Protokolleinträge aus dem Simulator (Streuungen, Delta E, Zeiten) sagen nichts über das echte Gerät. Sie zeigen nur, dass die Abläufe und die Auswertung stimmen.
- **Die Referenz.** Der RAL-Farbfächer, seine CIELAB-Werte und ihre Quelle liegen noch nicht vor (A41 bis A43). Alle Zahlen zur Farberkennung stammen aus dem Simulator mit den Nennwerten einer anderen Karte.
- **Der Messort eines Farbfelds** (`vision.patch_region`) und die Beleuchtung der Fotobox (A44).
- **Die Form der Kamerakorrektur** (A9) und alle Arbeitswerte der Bildverarbeitung: im Simulator gewählt, am Gerät mit einem echten Bild der Karte zu wiederholen.
- **Schatten und Glanz**: Der Simulator kennt keinen Schatten des Gegenstands in der Fotobox und keinen Glanz auf der Flüssigkeit.

## 5. Stand jeder Anforderung

Drei Stufen: **Simulation** = gebaut und in Simulation getestet. **wartet** = gebaut, die Prüfung ist nur am echten Gerät möglich. **nicht gebaut** mit Grund. Wo eine Anforderung in Simulation getestet ist und zusätzlich einen Treiber braucht, steht das in der Bemerkung.

### Bedienung und Zustandsführung

| ID | Prio | Stand | Bemerkung |
|---|---|---|---|
| F01 | Muss | nicht gebaut | Mechanik, kein Softwareteil (Formular T10) |
| F02 | Muss | wartet | Dashboard gebaut und gegen den Simulator geprüft (T13); eigenes WLAN und feste Adresse als Skript (`deploy/wlan-ap.sh`), nur am Pi prüfbar (A37) |
| F03 | Muss | Simulation | Zustandsautomat und Sperre vor den Aktoren; Auslegung A15 |
| F04 | Muss | Simulation | Anzeige aus dem Status in Simulation getestet; Displaytreiber wartet auf das Gerät |
| F05 | Muss | Simulation | Abbruch über das Dashboard in jedem Ablauf, protokolliert (T02, T13, A16) |
| F06 | Muss | Simulation | Start im Leerlauf, kein Signal vor der Initialisierung (T02); Verhalten der Hardware beim Einschalten wartet auf das Gerät |

### Farberkennung

| ID | Prio | Stand | Bemerkung |
|---|---|---|---|
| F10 | Muss | wartet | feste Einstellungen und ihre Kontrolle gebaut; ob die Kamera sie hält, zeigt nur das Gerät |
| F11 | Muss | Simulation | beide Wege (einzelne Farbfelder, Rasterkarte) in Simulation getestet; A9, A14, A41 bis A43. Mit einer Liste als Referenz gilt nur der Weg mit Einzelfeldern; die Kalibrierung mit Karte wird abgelehnt. Am Gerät offen: Messort, Fächer, seine Werte |
| F12 | Muss | Simulation | A12 |
| F13 | Muss | Simulation | Eingabe im Dashboard als Hex, RGB oder CIELAB; Skala gegenüber dem Fächer: A42 |
| F14 | Soll | Simulation | T04 in beiden Varianten (Farbfeld um Farbfeld, oder Karte); Wert am Gerät offen |

### Mischmodell und Rezeptberechnung

| ID | Prio | Stand | Bemerkung |
|---|---|---|---|
| F20 | Muss | Simulation | A1; Modell aus echten Datenpunkten wartet auf das Gerät |
| F21 | Muss | Simulation | A6 |
| F22 | Muss | Simulation | A4, T08; Rezept und erwartete Abweichung stehen vor dem Start im Dashboard |
| F23 | Muss | Simulation | |
| F24 | Soll | Simulation | A2, A3, T06 |

### Dosierung und Vermischung

| ID | Prio | Stand | Bemerkung |
|---|---|---|---|
| F30 | Muss | Simulation | von der Hardware-Abstraktion erzwungen; Pumpentreiber wartet auf das Gerät |
| F31 | Muss | Simulation | A13, T03 |
| F32 | Muss | Simulation | T08 |
| F33 | Muss | Simulation | T09; Rührer und Zeiten warten auf das Gerät |
| F34 | Soll | Simulation | T03 misst die Genauigkeit; Wert am Gerät offen. Wägezelle nicht gebaut (Kann) |
| F35 | Kann | nicht gebaut | Kann-Anforderung |

### Selbstkontrolle und Korrektur

| ID | Prio | Stand | Bemerkung |
|---|---|---|---|
| F40 | Muss | Simulation | Mittelung in Simulation getestet; Sensortreiber, Lage und Abschirmung warten auf das Gerät |
| F41 | Muss | Simulation | A10; dieselbe Referenz wie die Kamera, mit dem Fächer in einem zweiten Durchgang (A41 bis A43) |
| F42 | Muss | Simulation | CIEDE2000 aus colour-science |
| F43 | Muss | Simulation | A5 |
| F44 | Muss | Simulation | A7, A8, T08 |
| F45 | Muss | Simulation | jeder Durchgang gespeichert; CSV-Export im Dashboard (T15) |
| F46 | Soll | Simulation | T07 im Simulator erfüllt; Wert am Gerät offen |

### Betriebsarten

| ID | Prio | Stand | Bemerkung |
|---|---|---|---|
| F50 | Muss | Simulation | T14 |
| F51 | Muss | Simulation | A22, T15 |
| F52 | Soll | Simulation | A21, T15; Zusammenfassung im Dashboard |
| F53 | Muss | Simulation | geführte Abläufe für Pumpen, Kamera (Rasterkarte) und Sensor im Dashboard, mit Datum gespeichert. Kamera aus einzelnen Farbfeldern: Ablauf in der Steuerung und Adressen des Webservers gebaut und getestet, die Ansicht im Dashboard ist in Arbeit |

### Sicherheit und Störungen

| ID | Prio | Stand | Bemerkung |
|---|---|---|---|
| F60 | Muss | wartet | Trennung der Versorgung ist Hardware; Meldekontakt A19, Treiber gegen Nachbildung getestet |
| F61 | Muss | Simulation | T11 |
| F62 | Muss | Simulation | T11 |
| F63 | Muss | Simulation | T12, A17, A18, A46. Ausgang, der sich nicht abschalten lässt (Störungsart `stuck`): T12, Schritt `ausgang`, nur im Simulator. Jeder Fehler in der Behandlung einer Störung endet ebenfalls im sicheren Halt («Interner Fehler der Steuerung») |

### Gehäuse und Mechanik

| ID | Prio | Stand | Bemerkung |
|---|---|---|---|
| F70 bis F73 | Muss | nicht gebaut | Mechanik, kein Softwareteil (Formular T10) |

### Qualitätsziele

| ID | Prio | Stand | Bemerkung |
|---|---|---|---|
| Q01 | Soll | Simulation | T14: Erstmischung im Simulator 64 s; hängt am Gerät von Fördermenge und Rührzeit ab |
| Q02 | Muss | Simulation | Softwareteil: feste Einstellungen, Kalibrierung mit Datum, Neukalibrierung jederzeit. Die unveränderte Lage ist Mechanik |
| Q03 | Muss | wartet | kein eigener Code: Alle Tests lassen sich mit `klex.protokoll` nach dem Einbau wiederholen |
| Q04 | Muss | wartet | Dienst eingerichtet und aktiviert (am Gerät gesehen); ob er nach dem Einschalten von selbst startet, zeigt erst der nächste Neustart. Der Bau der Python-Umgebung wird zusätzlich bei jedem Push nachgestellt (`device-env`) |
| Q05 | Muss | wartet | tägliche Sicherung (Datenbank, Modelle, Berichte, Testprotokoll, Einstellungen, Referenzwerte) läuft am Gerät, erstes Archiv vorhanden; mit echten Daten noch nicht gesichert und zurückgespielt. Kopie in Projektordner und GitHub von Hand (A27) |
| Q06 | Soll | Simulation | T13: im Simulator wenige Millisekunden vom Melden der Steuerung bis zum Anschluss des Dashboards; über das WLAN des Pi offen |
