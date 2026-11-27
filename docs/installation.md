# Installation: von der leeren SD-Karte zum laufenden Gerät

Diese Anleitung führt in sieben Schritten zum betriebsbereiten kleX. Sie gilt für den Raspberry Pi 5 (8 GB) mit dem aktuellen Raspberry Pi OS (64 Bit, Debian 13 «Trixie», Python 3.13).

Zeitbedarf: etwa eine Stunde für die Software, ein halber Tag für Inbetriebnahme und erste Kalibrierung.

> **Stand.** Die Skripte und Treiber sind ohne Pi geschrieben und nur gegen nachgebildete Hardware getestet. Abschnitt 8 listet, was am echten Gerät noch zu bestätigen ist. Bitte dort abhaken.

## 1. SD-Karte schreiben

1. Am Laptop den **Raspberry Pi Imager** öffnen.
2. Gerät «Raspberry Pi 5», System «Raspberry Pi OS (64-bit)» wählen. Die Variante «Lite» ohne Desktop genügt.
3. In den Einstellungen des Imagers festlegen:
   - Hostname `klex`
   - Benutzername und Passwort
   - WLAN der Werkstatt mit Land `CH` (für die Installation braucht der Pi einmal Internet)
   - SSH einschalten
4. Karte schreiben, in den Pi stecken, einschalten.

## 2. Verkabelung

Alles spannungsfrei stecken. Die Pumpenverkabelung steht in `docs/pumpentest.md` und gilt hier genauso: Pumpen an 5 V vom MeanWell-Netzteil, nie vom Pi; gemeinsame Masse; PCA9685 VCC an 3,3 V; V+ frei.

Die Pins unten sind die Standardwerte der Software (`settings.wiring`). Wird anders verdrahtet, die Werte in `data/klex.toml` anpassen (Abschnitt 6), nicht den Code.

| Bauteil | Anschluss am Bauteil | Pi (GPIO) | Pin am Pi |
|---|---|---|---|
| PCA9685 und AS7341 | VCC / VIN | 3,3 V | 1 |
| | SDA | GPIO 2 | 3 |
| | SCL | GPIO 3 | 5 |
| | GND | GND | 6 |
| Display (ST7789) | VCC | 3,3 V | 17 |
| | GND | GND | 20 |
| | DIN / SDA (MOSI) | GPIO 10 | 19 |
| | CLK / SCL (SCLK) | GPIO 11 | 23 |
| | CS | GPIO 8 (CE0) | 24 |
| | DC | GPIO 25 | 22 |
| | RST | GPIO 24 | 18 |
| | BL | GPIO 18 | 12 |
| Not-Aus, Meldekontakt (Öffner) | Kontakt 1 | GPIO 27 | 13 |
| | Kontakt 2 | GND | 14 |
| Rührer, Schaltsignal | Eingang des Relaismoduls (oder Gate eines MOSFET) | GPIO 17 | 11 |
| Kamera | Flachbandkabel | Anschluss CAM/DISP 0 oder 1 | |

Hinweise:

- **Not-Aus.** Der Meldekontakt muss ein **Öffner** sein: im Normalzustand geschlossen nach GND, gedrückt offen. Nur so liest sich auch ein abgerissenes Kabel als «gedrückt». Der zweite Pol des Tasters trennt die 5 V von Pumpen und Rührplatte (F60).
- **Rührer (noch zu bestätigen, das Bauteil ist noch nicht da).** Vorgesehen ist ein gekaufter Magnetrührer für 5 V (etwa 1 A) mit Drehknopf für die Drehzahl. Er wird aus der 5-V-Versorgung der Pumpen gespeist, **hinter** dem Not-Aus, und von einem Relaismodul geschaltet. Der Pi gibt nur das Schaltsignal mit 3,3 V: ein mit HIGH (`wiring.stirrer_active_high = true`, Standard). Am Eingang des Relaismoduls gehört ein Pull-down-Widerstand, damit der Rührer beim Einschalten des Pi aus bleibt. Vor dem Kauf oder Einbau prüfen:
  - Schaltet das Relaismodul mit 3,3 V am Eingang sicher **ein mit HIGH**, und fällt es bei LOW ab? Viele günstige Relaisplatinen schalten mit LOW ein. Die sind hier falsch: Solange der Pi hochfährt, ist der Pin noch nicht gesetzt, und der Rührer würde laufen.
  - Läuft der Rührer **von selbst mit derselben Drehzahl wieder an**, wenn die 5 V zurückkommen? Die Software schaltet ihn nur über die Versorgung ein und aus. Ein Rührer, der nach dem Einschalten einen Tastendruck braucht, ist nicht brauchbar.
  - Der Drehknopf wird einmal eingestellt und nach der Kalibrierung nicht mehr angefasst (`docs/kalibrierung.md`, Abschnitt 0).
- **Kamera.** Der Pi 5 hat den schmalen 22-poligen Anschluss. Das Camera Module 3 braucht dafür das Kabel «Raspberry Pi 5 Camera Cable» (22 auf 15 Pole).
- **Beleuchtung der Fotobox.** Die Software schaltet und prüft sie nicht. Sie muss mit der Versorgung des Geräts an sein und immer gleich hell bleiben: Die Kamerakalibrierung gilt nur für dieses Licht (Q02). Ein Licht, das aus ist, zeigt sich nur als dunkles Bild, nicht als Störung.
- **Display.** Das genaue Modul ist noch nicht bekannt. Angenommen ist ein ST7789 mit 240 x 240 Bildpunkten.

## 3. Software installieren

Am Pi anmelden (`ssh benutzer@klex.local`), dann:

```bash
sudo apt update && sudo apt install -y git
git clone https://github.com/klex-idpa/klex.git
cd klex
./deploy/install.sh
```

Das Repository ist privat: Für `git clone` braucht der Pi einen Zugang (Deploy-Key oder persönliches Token).

`install.sh` installiert die Systempakete (picamera2, smbus2, gpiozero, lgpio, spidev), schaltet I2C und SPI ein, legt die Python-Umgebung an, richtet den Dienst `klex` und die tägliche Datensicherung ein. Das Skript kann beliebig oft wiederholt werden. Am Schluss sagt es, ob ein Neustart nötig ist. Auf dem echten Gerät (Raspberry Pi OS mit Debian 13) war er es nicht: I2C und SPI waren sofort da, und der Benutzer war schon in allen Gruppen.

Danach prüfen:

```bash
/usr/sbin/i2cdetect -y 1       # erwartet: 39 (Farbsensor), 40 und 70 (PCA9685)
.venv/bin/python -c "from picamera2 import Picamera2; print(Picamera2.global_camera_info())"   # erwartet: imx708
systemctl is-enabled klex      # enabled: startet ab dem nächsten Einschalten
```

`i2cdetect` liegt in `/usr/sbin`, das bei einem normalen Benutzer nicht im Suchpfad steht. Mit dem vollen Pfad läuft es ohne `sudo`, weil der Benutzer in der Gruppe `i2c` ist.

## 4. Inbetriebnahme: jede Komponente einzeln

Vor diesem Abschnitt den Dienst anhalten, damit er die Hardware nicht belegt:

```bash
sudo systemctl stop klex
```

Alle Befehle im Ordner `klex` ausführen. Jedes Skript sagt, was zu sehen sein soll, und endet mit ausgeschalteter Hardware.

| Nr. | Befehl | Prüft | In Ordnung, wenn |
|---|---|---|---|
| 1 | `python3 tools/pumpentest.py scan` | I2C, PCA9685 | «PCA9685 antwortet an 0x40» |
| 2 | `python3 tools/pumpentest.py forward 3` | eine Pumpe, Signal | Pumpe läuft 3 s und stoppt (Details: `docs/pumpentest.md`) |
| 3 | `.venv/bin/python tools/pumpenbanktest.py` | alle fünf Pumpen über den Treiber | jede Pumpe läuft 2 s allein, danach steht alles |
| 4 | `.venv/bin/python tools/notaustest.py` | Not-Aus-Eingang | jeder Druck erscheint als «GEDRÜCKT», Kabel abziehen ebenfalls |
| 5 | `.venv/bin/python tools/ruehrertest.py` | Rührer | dreht 5 s, steht danach. Mit `--seconds 10 --repeat 3` dreimal: Er muss jedes Mal von selbst mit derselben Drehzahl anlaufen. Anlauf- und Auslaufzeit stoppen und notieren (für `stirring.stir_time_s` und `settle_time_s`) |
| 6 | `.venv/bin/python tools/sensortest.py` | Farbsensor | zehn Messungen, Streuung klein, keine Warnung des Skripts. Über dem weissen Untergrund soll der hellste Kanal zwischen 50 und 90 % des Vollausschlags liegen |
| 7 | `.venv/bin/python tools/kameratest.py` | Kamera | Bild gespeichert, keine «ABWEICHUNG», Bild scharf und farbrichtig |
| 8 | `.venv/bin/python tools/displaytest.py` | Display | Balken Rot, Grün, Blau, Weiss von links, danach alle Zustände lesbar |

Danach zwei Prüfungen von Hand:

- **Not-Aus im Lauf (T11).** `pumpenbanktest.py --channel 0 --seconds 20` starten und den Not-Aus drücken: Die Pumpe muss sofort stehen (die Hardware trennt die 5 V).
- **Nach dem Einschalten läuft nichts (T02, F06).** Pi und Pumpennetzteil aus- und einschalten: Keine Pumpe und kein Rührer darf sich bewegen, weder beim Hochfahren noch danach.

Dienst wieder starten:

```bash
sudo systemctl start klex
```

## 5. WLAN des Geräts einrichten

Das Gerät öffnet sein eigenes WLAN für den Laptop (F02). **Erst am Schluss ausführen:** Danach hat der Pi kein Internet mehr über WLAN. Nicht über eine SSH-Verbindung durch dasselbe WLAN starten, sondern mit Bildschirm und Tastatur oder über ein Netzwerkkabel.

```bash
./deploy/wlan-ap.sh
```

Das Skript fragt nach dem WLAN-Passwort (mindestens 8 Zeichen). Danach:

- WLAN-Name: `kleX`
- Adresse des Geräts: `10.42.0.1`
- Am Laptop mit `kleX` verbinden und im Browser `http://10.42.0.1` öffnen. Der Dienst `klex` lauscht auf Port 80, eine Portangabe ist nicht nötig. (Von Hand gestartet, mit `python -m klex.api`, lauscht die Software auf Port 8000: `http://10.42.0.1:8000`.)

Name und Adresse lassen sich vor dem Aufruf ändern: `KLEX_WLAN_SSID=... KLEX_WLAN_ADDRESS=10.42.0.1/24 ./deploy/wlan-ap.sh`.

Zurück ins normale WLAN, zum Beispiel für ein Update: `sudo nmcli connection delete klex-ap`, danach `sudo nmcli --ask dev wifi connect <Name>`.

## 6. Einstellungen anpassen

Alle Werte liegen in `data/klex.toml` (die Datei ist optional; ohne sie gelten die Standardwerte). Beispiel:

```toml
[wiring]
pump_stop_trim_us = [0, 20, 0, 0, -20]   # Pumpe 1 und 4 krochen beim Stopp
stirrer_output = "pca9685"               # Rührer am PCA9685 statt am GPIO
stirrer_pca_channel = 15
display_rotation = 180

[sensor]
gain = 4
```

Nach einer Änderung: `sudo systemctl restart klex`. Ein Tippfehler im Namen einer Einstellung wird beim Start als Fehler gemeldet.

## 7. Erste Kalibrierung: die Reihenfolge

Die Kalibrierungen bauen aufeinander auf. Alle laufen geführt im Dashboard, Ansicht **Kalibrierung** (F53). Vorher muss das Gerät fertig zusammengebaut sein: Kamera, Beleuchtung und Sensor dürfen danach nicht mehr verschoben werden (Q02), sonst von vorn.

Diese Tabelle ist die Übersicht. **Jeden Schritt einzeln, mit Mengen, erwarteten Werten und Fehlersuche, beschreibt `docs/kalibrierung.md`.**

| Schritt | Was | Wozu | Voraussetzung |
|---|---|---|---|
| 1 | **Pumpen**, jeder Kanal einzeln, mit der echten Flüssigkeit | Fördermenge in ml/s und Nachlauf (F31) | Schläuche gefüllt, Messzylinder oder Waage |
| 2 | **Kamera** mit der Referenzfarbkarte in der Fotobox | Korrekturmatrix Kamera nach CIELAB (F11) | feste Kameraeinstellungen stimmen: Weiss der Karte unter 240 |
| 3 | **Farbsensor**: Dunkelwert, Weisswert, dann die Felder der Referenzkarte an der Messposition | Korrekturmatrix Sensor nach CIELAB (F41) | Sensor und Beleuchtung fest montiert, Sensor nicht in Sättigung |
| 4 | **Datenerfassung** (Ansicht Betriebsarten) | Datenpunkte für das Mischmodell (F51, F20) | Schritte 1 und 3 |
| 5 | **Mischmodell** erstellen und prüfen | Rezepte berechnen (F20, T06) | genügend Datenpunkte |
| 6 | **Selbsttest** | Gesamtprüfung (F52) | Schritte 1 bis 5 |
| 7 | **Tests protokollieren** (`.venv/bin/python -m klex.protokoll`, Abschnitt «Testprotokoll» unten) | Einträge fürs Testprotokoll (Kapitel 8) | Schritte 1 bis 5 |

Vor Schritt 1 lohnt sich ein Blick auf die Werte aus `sensortest.py` und `kameratest.py`: Sind Verstärkung, Belichtung und Fokus noch nicht passend, zuerst in `data/klex.toml` einstellen. Jede spätere Änderung daran macht die Kalibrierungen 2 und 3 ungültig. Dasselbe gilt für die Rühr- und Beruhigungszeit (`stirring.stir_time_s`, `settle_time_s`): aus den gemessenen Anlauf- und Auslaufzeiten des Rührers setzen, bevor Datenpunkte erfasst werden.

Ohne Kalibrierung bietet das Dashboard die betroffenen Funktionen nicht an: Erfassen braucht die Kamerakalibrierung, Mischen, Datenerfassung und Selbsttest brauchen die Sensorkalibrierung. Ohne Pumpenkalibrierung rechnet die Software mit 1,0 ml/s; das reicht zum Ausprobieren, nicht zum Mischen. Ohne Modell aus eigenen Datenpunkten rechnet sie mit geschätzten Koeffizienten; die Rezepte sind dann unbrauchbar.

Die Herstellerwerte der Referenzkarte gehören als `data/referenzkarte.json` auf den Pi. Ohne diese Datei rechnet die Software mit Nennwerten.

## Testprotokoll (Kapitel 8)

Das Protokollprogramm führt die Tests mit Softwareteil am Gerät durch und schreibt die Einträge nach `data/protokoll/testprotokoll.md`. Es braucht die Hardware für sich allein:

```bash
sudo systemctl stop klex
.venv/bin/python -m klex.protokoll liste              # was es gibt
.venv/bin/python -m klex.protokoll T03 --wer "Name"   # ein Test
.venv/bin/python -m klex.protokoll alle --wer "Name"  # alle, etwa zwei Stunden
sudo systemctl start klex
```

Das Programm sagt bei jedem Schritt, was zu tun ist, und wartet. `Ctrl-C` bricht ab; Pumpen und Rührer werden dabei ausgeschaltet. Fehlt eine Kalibrierung, trägt es den Test als «nicht durchgeführt» ein. Die leeren Formulare für T01, T10, T16, T18, T19 und T20 stehen in `docs/testformulare.md`.

Die Befehle beginnen am Pi mit `.venv/bin/python`, wie die Skripte in `tools/`. Nicht `uv run` verwenden: `uv run` will zusätzlich die Entwicklungswerkzeuge installieren, und der Pi hat im Betrieb kein Internet.

Für T13 und den Schritt «dashboard» von T12 liefert das Protokollprogramm das Dashboard selbst aus, weil der Dienst angehalten ist: Adresse `http://10.42.0.1:8000` (Port 8000, nicht 80). Das Programm nennt die Adresse.

Der Ordner `data/protokoll/` ist Teil der täglichen Sicherung. Nach einer Testsitzung lohnt sich eine Sicherung von Hand: `./deploy/backup.sh`.

## Datensicherung (Q05)

Der Pi sichert täglich (und zehn Minuten nach jedem Einschalten) die Datenbank (Kalibrierungen, Datenpunkte, Vorgänge, Ereignisse), die Modelle, die Berichte unter `exports/`, die Einstellungen und die Meldungen des Diensts in ein Archiv unter `~/klex-backup/`. Die letzten 30 Archive bleiben erhalten.

| Aufgabe | Befehl |
|---|---|
| Sofort sichern | `./deploy/backup.sh` |
| Auf einen USB-Stick sichern | `./deploy/backup.sh /media/<Benutzer>/<Stick>/klex` |
| Zustand der täglichen Sicherung | `systemctl list-timers klex-backup.timer` |
| Sicherungen auf den Laptop holen (Laptop im WLAN `kleX`) | `scp -r <Benutzer>@10.42.0.1:klex-backup ./` |

Die geholten Archive gehören in den Projektordner und von dort ins GitHub-Repository; der Pi selbst hat im Betrieb kein Internet.

Zurückspielen: Dienst anhalten, das Archiv entpacken, den Inhalt nach `data/` kopieren, Dienst starten.

## Betrieb und Fehlersuche

| Aufgabe | Befehl |
|---|---|
| Zustand des Diensts | `systemctl status klex` |
| Meldungen mitlesen | `journalctl -u klex -f` |
| Neu starten | `sudo systemctl restart klex` |
| Software aktualisieren (mit Internet) | `git pull && ./deploy/install.sh && sudo systemctl restart klex` |

Dashboard und Statusdisplay zeigen eine Störung auf Deutsch («Störung Farbsensor: keine Antwort»). Die technische Meldung steht im Ereignisprotokoll und in `journalctl -u klex`, auf Englisch, in der Form `Komponente: Art (Einzelheit)`.

| Anzeige (Dashboard) | Technische Meldung | Ursache und Abhilfe |
|---|---|---|
| Störung Pumpen: keine Antwort | `pumps: missing` | PCA9685 antwortet nicht: I2C-Kabel, 3,3 V, `/usr/sbin/i2cdetect -y 1` |
| Störung Farbsensor: keine Antwort | `sensor: missing` | AS7341 antwortet nicht: Kabel, Adresse 0x39 |
| Störung Farbsensor: fehlerhafte Antwort | `sensor: io (AS7341 saturated ...)` | zu hell: `sensor.gain` oder `sensor.led_current_ma` senken |
| Störung Kamera: keine Antwort | `camera: missing` | Flachbandkabel prüfen; `rpicam-hello --list-cameras` zeigt, ob das System die Kamera sieht |
| Störung Kamera: fehlerhafte Antwort | `camera: io (camera does not hold the fixed settings ...)` | die Kamera übernimmt einen festen Wert nicht: `tools/kameratest.py` zeigt, welchen |
| Störung Not-Aus-Eingang, oder dauernd «Not-Aus betätigt» | `estop: ...` | Meldekontakt offen: Taster entriegeln, Kabel und Öffner prüfen |
| Störung: Verbindung zum Dashboard verloren | | Laptop hat das WLAN `kleX` verlassen oder der Browser wurde während eines Ablaufs geschlossen: neu verbinden, quittieren |

Nach dem Beheben einer Störung im Dashboard **quittieren**: Erst dann nimmt die Software die Komponente wieder in Betrieb.

| Beobachtung | Ursache und Abhilfe |
|---|---|
| Display dunkel, keine Störung | das Display kann sich nicht melden: Kabel, `display_spi_mode`, `tools/displaytest.py` |
| Pumpe kriecht nach dem Lauf | `wiring.pump_stop_trim_us` für diesen Kanal, oder `pump_stop_hold_s = 0` |
| Pumpe fördert rückwärts | `wiring.pump_run_pulse_us` für diesen Kanal auf 2500 |

## 8. Am Gerät zu bestätigen

Diese Punkte sind Annahmen aus Datenblättern und Dokumentation. Jeder wird mit dem genannten Schritt geprüft. Was am echten Gerät schon geprüft ist, steht mit Datum und Befehl dabei (Raspberry Pi 5 Model B Rev 1.1, Debian 13, Kernel 6.18, Python 3.13.5, libcamera 0.7.2).

**Pumpen (DFR0523 am PCA9685)**

- [ ] Die Pumpe reagiert auf 50 Pulse pro Sekunde. Das DFRobot-Wiki nennt in der Tabelle «500 Hz», das eigene Beispiel nutzt die Servo-Bibliothek mit 50 Hz. (`pumpentest.py forward 3`)
- [ ] Die Pumpe erkennt das Signal mit 3,3 V Pegel (PCA9685 an 3,3 V). Das Wiki nennt keinen Pegel.
- [ ] Ohne Signal (Ausgang aus) steht die Pumpe sofort und sicher.
- [ ] Bei 1500 µs steht die Pumpe; sonst Trim je Kanal bestimmen. (`pumpentest.py stop`, `--stop-us`)
- [ ] Förderrichtung jedes Kanals. (`pumpenbanktest.py`)

**Rührer**

- [ ] Wie die Rührplatte geschaltet wird, ist im Pflichtenheft offen. Vorgesehen ist ein Magnetrührer für 5 V mit Drehknopf, geschaltet von einem Relaismodul an GPIO 17 (ein mit HIGH). Bauteil und Polung (`stirrer_active_high`) bestätigen.
- [ ] Der Rührer läuft von selbst mit derselben Drehzahl wieder an, wenn die 5 V zurückkommen. (`ruehrertest.py --seconds 10 --repeat 3`)
- [ ] Anlauf- und Auslaufzeit gemessen, `stirring.stir_time_s` und `settle_time_s` danach gesetzt.
- [ ] Der Rührer bleibt beim Einschalten und Hochfahren des Pi aus.

**Not-Aus**

- [ ] Der Meldekontakt ist ein Öffner nach GND an GPIO 27. Kabel abziehen liest sich als «gedrückt». (`notaustest.py`) Teilweise bestätigt am 27.11.2026: Ohne angeschlossenen Kontakt liest sich GPIO 27 als «GEDRÜCKT», der offene Kreis ist also sicher; der GPIO-Zugriff über lgpio funktioniert auf dem Pi 5. Offen: der echte Taster.

**Farbsensor (AS7341)**

- [ ] `sensor.gain = 8` ist als Verstärkungsfaktor 8x umgesetzt (Registerwert 4), nicht als Registerwert 8.
- [ ] Die LED des Sensormoduls hängt am LED-Treiber des AS7341 (Pin LDR) und leuchtet bei «LED ein».
- [ ] Mit Verstärkung, Integrationszeit und LED-Strom liegt der hellste Kanal über dem weissen Untergrund zwischen 50 und 90 % des Vollausschlags. Weiss ist das Hellste, was der Sensor je sieht: Darüber droht Sättigung, darunter bleibt Auflösung ungenutzt, und jede Mischung ist dunkler. Das Skript warnt hart erst unter 10 % und über 90 %; zwischen 10 und 50 % gibt es einen Hinweis. (`sensortest.py`)

**Kamera (Camera Module 3)**

- [ ] Alle Controls aus Kapitel 8 der Schnittstellen werden auf dem Pi 5 angenommen, `AfMode` als Zahl 0 genügt. (`kameratest.py`: keine Fehlermeldung, keine «ABWEICHUNG») Teilweise bestätigt am 27.11.2026: Alle 13 Namen gibt es in der installierten libcamera, und `AfModeEnum.Manual` ist 0. Offen: ob die angeschlossene Kamera sie übernimmt.
- [ ] Rot ist rot: Format «BGR888» liefert R, G, B. (`kameratest.py`, etwas Rotes ins Bild halten)
- [ ] Drei Bilder derselben Szene sind gleich: keine Automatik mehr aktiv, auch nicht die nachgeführte Randabschattung (`rpi.alsc`, `n_iter = 0`).
- [x] Die Abstimmungsdatei heisst auf dem Pi `imx708.json` (bei der Weitwinkel-Variante `imx708_wide.json`). Bestätigt am 27.11.2026: picamera2 lädt auf dem Pi 5 `/usr/share/libcamera/ipa/rpi/pisp/imx708.json`, darin `rpi.contrast.ce_enable = 1` und `rpi.alsc.n_iter = 100`, die der Treiber auf 0 setzt (`Picamera2.load_tuning_file("imx708.json")`).

**Display**

- [ ] Das Modul ist ein ST7789 mit 240 x 240. Farben, Lage und Drehung stimmen; sonst `display_invert`, Offsets, `display_rotation`, `display_spi_mode`. (`displaytest.py`)
- [ ] Pins DC 25, RST 24, BL 18 und Pegel der Hintergrundbeleuchtung.

**System**

- [x] `./deploy/install.sh` läuft auf dem frischen System durch; `raspi-config nonint do_i2c 0` und `do_spi 0` schalten die Busse ein. Bestätigt am 27.11.2026: `/dev/i2c-1` und `/dev/spidev0.0` entstanden ohne Neustart, der Benutzer war schon in `i2c`, `spi`, `gpio` und `video` (`raspi-config nonint get_i2c` und `get_spi` ergeben 0, `id`).
- [x] Die Python-Umgebung mit Systempaketen funktioniert: picamera2 aus apt arbeitet mit dem numpy aus der Umgebung zusammen. Bestätigt am 27.11.2026 für das Laden: Die Umgebung läuft auf `/usr/bin/python3` 3.13.5 mit Systempaketen; libcamera, picamera2, simplejpeg und av (gebaut für numpy 2.2 aus apt) laden mit numpy 2.5.5 aus der Umgebung. Eine echte Aufnahme prüfen die Punkte zur Kamera.
- [ ] `./deploy/wlan-ap.sh`: Das WLAN `kleX` erscheint, der Laptop erhält eine Adresse, das Dashboard ist unter `http://10.42.0.1` (Port 80) erreichbar, auch nach einem Neustart (T13).
- [x] Der Dienst darf Port 80 öffnen. Bestätigt am 27.11.2026: Mit `AmbientCapabilities=CAP_NET_BIND_SERVICE` öffnet der normale Benutzer Port 80, ohne die Zeile verweigert der Kernel (`sudo systemd-run --wait --pipe -p User=<Benutzer> -p AmbientCapabilities=CAP_NET_BIND_SERVICE ...`). Falls es trotzdem einmal klemmt, gilt als Ausweg `http://10.42.0.1:8000`: in `/etc/systemd/system/klex.service` die Zeile `Environment=KLEX_PORT=80` entfernen, `sudo systemctl daemon-reload`, `sudo systemctl restart klex`.
- [ ] Der Dienst `klex` startet nach dem Einschalten von selbst (Q04).
- [ ] Die Beleuchtung der Fotobox ist mit der Versorgung an und bleibt gleich hell.
- [x] Die Sicherung läuft: Nach zehn Minuten liegt ein Archiv in `~/klex-backup/`. Bestätigt am 27.11.2026: zehn Minuten nach dem Einschalten lief `klex-backup.service` und schrieb ein Archiv (`systemctl list-timers klex-backup.timer`, `journalctl -u klex-backup`).
