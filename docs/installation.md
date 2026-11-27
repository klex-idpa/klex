# Installation: von der leeren SD-Karte zum laufenden Gerät

Diese Anleitung führt in sieben Schritten zum betriebsbereiten kleX. Sie gilt für den Raspberry Pi 5 (8 GB) mit dem aktuellen Raspberry Pi OS (64 Bit, Debian 13 «Trixie», Python 3.13). Am Gerät des Teams bestätigt: Raspberry Pi 5 Model B Rev 1.1, Debian 13 (trixie), Python 3.13.5.

Wo in dieser Anleitung `<Benutzer>` steht, ist der Benutzername gemeint, der beim Schreiben der SD-Karte gewählt wurde. Die Software setzt keinen bestimmten Namen voraus: `install.sh` richtet den Dienst für den Benutzer ein, der das Skript ausführt.

Zeitbedarf: etwa eine Stunde für die Software, ein halber Tag für Inbetriebnahme und erste Kalibrierung.

> **Stand.** Die Skripte und Treiber sind ohne Pi geschrieben und gegen nachgebildete Hardware getestet. Am Pi des Teams sind bisher nur das System (Modell, Betriebssystem, Python) und das Einschalten von I2C bestätigt. Abschnitt 8 listet, was am echten Gerät noch zu bestätigen ist. Bitte dort abhaken.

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
| Display (DFRobot DFR0649, ST7789) | VCC | 3,3 V | 17 |
| | GND | GND | 20 |
| | DIN / SDA (MOSI) | GPIO 10 | 19 |
| | CLK / SCL (SCLK) | GPIO 11 | 23 |
| | CS | GPIO 8 (CE0) | 24 |
| | DC | GPIO 25 | 22 |
| | RST | GPIO 24 | 18 |
| | BL | GPIO 18 | 12 |
| Not-Aus (DFRobot FIT0156), Meldekontakt (Öffner) | Kontakt 1 | GPIO 27 | 13 |
| | Kontakt 2 | GND | 14 |
| Rührer, Schaltsignal | Signaleingang des Relaismoduls (DFRobot DFR0251) | GPIO 17 | 11 |
| Kamera | Flachbandkabel | Anschluss CAM/DISP 0 oder 1 | |

Hinweise:

- **Not-Aus (DFRobot FIT0156, 22 mm, zwei Kontaktblöcke; noch zu bestätigen, das Bauteil ist noch nicht da).** Der Meldekontakt muss ein **Öffner** sein: im Normalzustand geschlossen nach GND, gedrückt offen. Nur so liest sich auch ein abgerissenes Kabel als «gedrückt». Der zweite Kontaktblock trennt die 5 V von Pumpen und Rührer (F60). **Vor dem Anschliessen mit dem Multimeter prüfen, welcher der beiden Blöcke beim Drücken öffnet und welcher schliesst** (Durchgangsprüfung, entriegelt und gedrückt). Der Block, der die 5 V trennt, muss beim Drücken öffnen. Hat der Taster für den Meldekontakt nur einen Schliesser, lässt sich die Polung umstellen (`wiring.estop_pressed_is_high = false`); ein abgerissenes Kabel liest sich dann aber als «nicht gedrückt», und die Störung des Eingangs fällt nicht mehr auf. Der Öffner ist deshalb die richtige Wahl.
- **Rührer (noch zu bestätigen, die Bauteile sind noch nicht da).** Gewählt sind der Mini-Magnetrührer MIN-1 (CitySun S83121, 5 V, 1 A, Drehknopf für die Drehzahl) mit PTFE-Rührfischen 6 x 30 mm und das Relaismodul DFRobot Gravity DFR0251 (16 A). Der Rührer wird aus der 5-V-Versorgung der Pumpen gespeist, **hinter** dem Not-Aus, und vom Relais geschaltet. Der Pi gibt nur das Schaltsignal an GPIO 17: ein mit HIGH (`wiring.stirrer_active_high = true`, Standard). Laut Hersteller schaltet das Modul ab 3,0 V am Eingang mit HIGH ein, hat einen Pull-down von 100 kOhm und ist beim Einschalten der Versorgung aus. Das passt: Solange der Pi hochfährt, ist der Pin nicht gesetzt, und der Rührer bleibt aus. Ein anderes Relaismodul muss dieselben drei Eigenschaften haben; viele günstige Relaisplatinen schalten mit LOW ein und sind hier falsch. Am Gerät zu prüfen:
  - Das Relais zieht mit den 3,3 V des Pi sicher an und fällt bei LOW ab. (`ruehrertest.py`)
  - Der Rührer bleibt beim Einschalten und Hochfahren des Pi aus.
  - Der Rührer läuft **von selbst mit derselben Drehzahl wieder an**, wenn die 5 V zurückkommen. Die Software schaltet ihn nur über die Versorgung ein und aus.
  - Der Drehknopf wird einmal eingestellt und nach der Kalibrierung nicht mehr angefasst (`docs/kalibrierung.md`, Abschnitt 0).
- **Kamera.** Der Pi 5 hat den schmalen 22-poligen Anschluss. Das Camera Module 3 braucht dafür das Kabel «Raspberry Pi 5 Camera Cable» (22 auf 15 Pole).
- **Beleuchtung der Fotobox (noch zu bestätigen).** Gewählt ist ein LED-Streifen für 5 V mit USB-Stecker, neutralweiss, dimmbar, ohne Angabe des CRI. Er steckt an einem USB-Anschluss des Pi und hängt **nicht** hinter dem Not-Aus: Er leuchtet, solange der Pi Strom hat. Immer mit voller Helligkeit betreiben und den Dimmer danach nicht mehr anfassen. Am Gerät zu prüfen: dass der Streifen nach dem Aus- und Einschalten **von selbst** mit voller Helligkeit wieder leuchtet (manche Dimmer starten aus oder gedimmt). Die Software schaltet und prüft das Licht nicht. Die Kamerakalibrierung gilt nur für dieses Licht in dieser Helligkeit (Q02); ein Licht, das aus ist, zeigt sich nur als dunkles Bild, nicht als Störung.
- **Display (noch zu bestätigen).** Gewählt ist das DFRobot DFR0649: 1,54 Zoll, 240 x 240, ST7789, SPI, mit CS-Anschluss. Das entspricht den Standardwerten der Software (SPI-Modus 0, CS an CE0).

## 3. Software installieren

Am Pi anmelden (`ssh <Benutzer>@klex.local`), zuerst den Deploy-Key einrichten (nach dem Kasten beschrieben), dann:

```bash
sudo apt update && sudo apt install -y git
git clone git@github.com:klex-idpa/klex.git   # braucht den Deploy-Key, siehe unten
cd klex
./deploy/install.sh
```

Das Repository ist privat. Der Pi des Teams liest es mit einem **Deploy-Key**: einem SSH-Schlüssel, der nur für dieses eine Repository gilt und nur lesen darf. Einrichten, einmal:

1. Am Pi einen Schlüssel erzeugen und den öffentlichen Teil anzeigen:

   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/klex_deploy -N "" -C "kleX Pi"
   cat ~/.ssh/klex_deploy.pub
   ```
2. Auf GitHub im Repository unter *Settings, Deploy keys, Add deploy key* den öffentlichen Teil eintragen, ohne Schreibrecht. In der Organisation `klex-idpa` müssen Deploy-Keys erlaubt sein (*Organization settings, Deploy keys*); ohne diese Einstellung fehlt der Knopf.
3. Am Pi dem Schlüssel das Repository zuordnen, in `~/.ssh/config`:

   ```
   Host github.com
       IdentityFile ~/.ssh/klex_deploy
       IdentitiesOnly yes
   ```
4. Danach die Befehle im Kasten oben ausführen. Der Klon läuft über SSH mit diesem Schlüssel; `~/klex` folgt dann dem Zweig `main` (`git -C ~/klex status`), und ein Update ist `git pull`.

Ohne Internet am Pi (im eigenen WLAN `kleX`) geht es auch umgekehrt: Am Laptop mit Zugang zum Repository den Stand holen und per SSH auf den Pi schieben, zum Beispiel `git push <Benutzer>@10.42.0.1:klex main:main` in ein Repository am Pi, das Pushes in den ausgecheckten Zweig erlaubt (`git -C ~/klex config receive.denyCurrentBranch updateInstead`). Danach am Pi `./deploy/install.sh` und `sudo systemctl restart klex`.

`install.sh` installiert die Systempakete (picamera2, smbus2, gpiozero, lgpio, spidev), schaltet I2C und SPI ein (`sudo raspi-config nonint do_i2c 0` und `do_spi 0`), legt die Python-Umgebung an, richtet den Dienst `klex` und die tägliche Datensicherung ein. Das Skript kann beliebig oft wiederholt werden. Am Schluss sagt es, ob ein Neustart nötig ist. Auf dem echten Gerät (Raspberry Pi OS mit Debian 13) war er es nicht: Auf dem frischen System war I2C aus und `python3-smbus2` schon vorhanden; nach dem Skript waren `/dev/i2c-1` und `/dev/spidev0.0` sofort da, und der Benutzer war schon in allen Gruppen.

Danach prüfen:

```bash
/usr/sbin/i2cdetect -y 1       # erwartet: 39 (Farbsensor), 40 und 70 (PCA9685)
.venv/bin/python -c "from picamera2 import Picamera2; print(Picamera2.global_camera_info())"   # erwartet: imx708
systemctl is-enabled klex      # enabled: startet ab dem nächsten Einschalten
```

`i2cdetect` liegt in `/usr/sbin`, das bei einem normalen Benutzer nicht im Suchpfad steht (ohne Pfad: «command not found»). Mit dem vollen Pfad läuft es ohne `sudo`, weil der Benutzer in der Gruppe `i2c` ist. Ohne angeschlossene Bauteile zeigt der Scan nur `--`, und `global_camera_info()` gibt `[]` zurück.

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
| 2 | **Kamera**: Weissbild der leeren Fotobox, dann Farbfeld um Farbfeld des Farbfächers am Messort (oder ein Bild einer Rasterkarte) | Korrekturmatrix Kamera nach CIELAB (F11) | feste Kameraeinstellungen stimmen: Weiss der Karte unter 240 |
| 3 | **Farbsensor**: Dunkelwert, Weisswert, dann dieselben Farbfelder des Fächers an der Messposition | Korrekturmatrix Sensor nach CIELAB (F41) | Sensor und Beleuchtung fest montiert, Sensor nicht in Sättigung |
| 4 | **Datenerfassung** (Ansicht Betriebsarten) | Datenpunkte für das Mischmodell (F51, F20) | Schritte 1 und 3 |
| 5 | **Mischmodell** erstellen und prüfen | Rezepte berechnen (F20, T06) | genügend Datenpunkte |
| 6 | **Selbsttest** | Gesamtprüfung (F52) | Schritte 1 bis 5 |
| 7 | **Tests protokollieren** (`.venv/bin/python -m klex.protokoll`, Abschnitt «Testprotokoll» unten) | Einträge fürs Testprotokoll (Kapitel 8) | Schritte 1 bis 5 |

Vor Schritt 1 lohnt sich ein Blick auf die Werte aus `sensortest.py` und `kameratest.py`: Sind Verstärkung, Belichtung und Fokus noch nicht passend, zuerst in `data/klex.toml` einstellen. Jede spätere Änderung daran macht die Kalibrierungen 2 und 3 ungültig. Dasselbe gilt für die Rühr- und Beruhigungszeit (`stirring.stir_time_s`, `settle_time_s`): aus den gemessenen Anlauf- und Auslaufzeiten des Rührers setzen, bevor Datenpunkte erfasst werden.

Ohne Kalibrierung bietet das Dashboard die betroffenen Funktionen nicht an: Erfassen braucht die Kamerakalibrierung, Mischen, Datenerfassung und Selbsttest brauchen die Sensorkalibrierung. Ohne Pumpenkalibrierung rechnet die Software mit 1,0 ml/s; das reicht zum Ausprobieren, nicht zum Mischen. Ohne Modell aus eigenen Datenpunkten rechnet sie mit geschätzten Koeffizienten; die Rezepte sind dann unbrauchbar.

Die Sollwerte des Farbfächers gehören als `data/referenzkarte.json` auf den Pi (Format: `docs/kalibrierung.md`, Abschnitt «Die Referenz: der Farbfächer»). Ohne diese Datei rechnet die Software mit den Nennwerten einer Karte, die das Team nicht hat. Der Messort eines Farbfelds im Bild (`vision.patch_region`) wird am Gerät eingestellt.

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
| Die Pumpen lassen sich nicht sicher abschalten. Sofort Not-Aus drücken ... | `pumps: stuck (...)` | der Treiber konnte nicht bestätigen, dass der Ausgang aus ist. Not-Aus gedrückt lassen, Versorgung trennen, I2C-Kabel und PCA9685 prüfen (`docs/bedienung.md`, «Ausgang lässt sich nicht abschalten») |
| Der Rührer lässt sich nicht sicher abschalten. Sofort Not-Aus drücken ... | `stirrer: stuck (...)` | Relais oder Schaltausgang klemmt: wie oben, dann Relais und Kabel an GPIO 17 prüfen |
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

- [ ] Rührer MIN-1 und Relaismodul DFR0251 an GPIO 17 (ein mit HIGH): Das Relais zieht mit 3,3 V an, die Polung (`stirrer_active_high`) stimmt.
- [ ] Der Rührer läuft von selbst mit derselben Drehzahl wieder an, wenn die 5 V zurückkommen. (`ruehrertest.py --seconds 10 --repeat 3`)
- [ ] Anlauf- und Auslaufzeit gemessen, `stirring.stir_time_s` und `settle_time_s` danach gesetzt.
- [ ] Der Rührer bleibt beim Einschalten und Hochfahren des Pi aus.

**Not-Aus**

- [ ] Not-Aus FIT0156: mit dem Multimeter bestimmt, welcher Kontaktblock öffnet. Der Meldekontakt ist ein Öffner nach GND an GPIO 27. Kabel abziehen liest sich als «gedrückt». (`notaustest.py`) Teilweise bestätigt am 27.11.2026: Ohne angeschlossenen Kontakt liest sich GPIO 27 als «GEDRÜCKT», der offene Kreis ist also sicher; der GPIO-Zugriff über lgpio funktioniert auf dem Pi 5. Offen: der echte Taster.

**Farbsensor (AS7341)**

- [ ] `sensor.gain = 8` ist als Verstärkungsfaktor 8x umgesetzt (Registerwert 4), nicht als Registerwert 8.
- [ ] Die LED des Sensormoduls hängt am LED-Treiber des AS7341 (Pin LDR) und leuchtet bei «LED ein».
- [ ] Mit Verstärkung, Integrationszeit und LED-Strom liegt der hellste Kanal über dem weissen Untergrund zwischen 50 und 90 % des Vollausschlags. Weiss ist das Hellste, was der Sensor je sieht: Darüber droht Sättigung, darunter bleibt Auflösung ungenutzt, und jede Mischung ist dunkler. Das Skript warnt hart erst unter 10 % und über 90 %; zwischen 10 und 50 % gibt es einen Hinweis. (`sensortest.py`)

**Kamera (Camera Module 3)**

- [ ] Alle Controls aus Kapitel 8 der Schnittstellen werden auf dem Pi 5 angenommen, `AfMode` als Zahl 0 genügt. (`kameratest.py`: keine Fehlermeldung, keine «ABWEICHUNG») Teilweise bestätigt am 27.11.2026: Alle 13 Namen gibt es in der installierten libcamera, und `AfModeEnum.Manual` ist 0. Offen: ob die angeschlossene Kamera sie übernimmt.
- [ ] Rot ist rot: Format «BGR888» liefert R, G, B. (`kameratest.py`, etwas Rotes ins Bild halten)
- [ ] Drei Bilder derselben Szene sind gleich: keine Automatik mehr aktiv, auch nicht die nachgeführte Randabschattung (`rpi.alsc`, `n_iter = 0`).
- [x] Die Abstimmungsdatei heisst auf dem Pi `imx708.json` (bei der Weitwinkel-Variante `imx708_wide.json`; dazu gibt es die beiden `_noir`-Varianten, `ls /usr/share/libcamera/ipa/rpi/pisp/imx708*.json`). Bestätigt am 27.11.2026: picamera2 lädt auf dem Pi 5 `/usr/share/libcamera/ipa/rpi/pisp/imx708.json`, darin `rpi.contrast.ce_enable = 1` und `rpi.alsc.n_iter = 100`, die der Treiber auf 0 setzt (`Picamera2.load_tuning_file("imx708.json")`). Welche Datei gilt, hängt vom Kameramodul ab; die Kamera war noch nicht angeschlossen (`Picamera2.global_camera_info()` ergab `[]`).

**Display**

- [ ] Das Display DFR0649 (ST7789, 240 x 240, mit CS) zeigt Farben, Lage und Drehung richtig; sonst `display_invert`, Offsets, `display_rotation`, `display_spi_mode`. (`displaytest.py`)
- [ ] Pins DC 25, RST 24, BL 18 und Pegel der Hintergrundbeleuchtung.

**System**

- [x] System: Raspberry Pi 5 Model B Rev 1.1, Debian 13 (trixie), Kernel 6.18.50+rpt-rpi-2712, Python 3.13.5 (`cat /proc/device-tree/model`, `grep PRETTY /etc/os-release`, `uname -r`, `/usr/bin/python3 --version`).
- [x] `./deploy/install.sh` läuft auf dem frischen System durch; `raspi-config nonint do_i2c 0` und `do_spi 0` schalten die Busse ein. Bestätigt am 27.11.2026: `/dev/i2c-1`, `/dev/spidev0.0` und `/dev/spidev0.1` entstanden ohne Neustart (`ls -la /dev/i2c-* /dev/spidev*`), `raspi-config nonint get_i2c` und `get_spi` ergeben 0, der Benutzer war schon in `i2c`, `spi`, `gpio` und `video` (`id`), Dienst und Sicherung sind eingerichtet (`systemctl is-enabled klex.service klex-backup.timer` ergibt zweimal `enabled`). `python3-smbus2` war auf dem frischen System schon vorhanden.
- [x] Systempakete: python3-picamera2 0.3.39, python3-libcamera 0.7.2, python3-smbus2 0.4.3, python3-gpiozero 2.0.1, python3-lgpio 0.2.2, python3-spidev 3.6, i2c-tools 4.4 (`dpkg-query -W python3-picamera2 ...`). uv 0.13.10 liegt in `~/.local/bin` (`~/.local/bin/uv --version`).
- [x] Die Python-Umgebung mit Systempaketen funktioniert: picamera2 aus apt arbeitet mit dem numpy aus der Umgebung zusammen. Bestätigt am 27.11.2026 für das Laden: Die Umgebung läuft auf `/usr/bin/python3` 3.13.5 mit Systempaketen (`head -5 ~/klex/.venv/pyvenv.cfg`: `home = /usr/bin`, `include-system-site-packages = true`); libcamera, picamera2, simplejpeg und av (gebaut für numpy 2.2 aus apt) laden mit numpy 2.5.5 aus der Umgebung, ebenso smbus2, gpiozero, lgpio, spidev und OpenCV (`.venv/bin/python -c "import picamera2, smbus2, gpiozero, lgpio, spidev, cv2, numpy, klex"`). Eine echte Aufnahme prüfen die Punkte zur Kamera.
- [ ] `./deploy/wlan-ap.sh`: Das WLAN `kleX` erscheint, der Laptop erhält eine Adresse, das Dashboard ist unter `http://10.42.0.1` (Port 80) erreichbar, auch nach einem Neustart (T13).
- [x] Der Dienst darf Port 80 öffnen. Bestätigt am 27.11.2026: Mit `AmbientCapabilities=CAP_NET_BIND_SERVICE` öffnet der normale Benutzer Port 80, ohne die Zeile verweigert der Kernel (`sudo systemd-run --wait --pipe -p User=<Benutzer> -p AmbientCapabilities=CAP_NET_BIND_SERVICE ...`). Der Dienst trägt `KLEX_PORT=80` und diese Zeile (`grep -E '^(Environment|AmbientCap)' /etc/systemd/system/klex.service`). Falls es trotzdem einmal klemmt, gilt als Ausweg `http://10.42.0.1:8000`: in `/etc/systemd/system/klex.service` die Zeile `Environment=KLEX_PORT=80` entfernen, `sudo systemctl daemon-reload`, `sudo systemctl restart klex`.
- [ ] Der Dienst `klex` startet nach dem Einschalten von selbst (Q04). Stand 27.11.2026: eingerichtet und aktiviert, seit der Installation aber noch nicht gestartet (`systemctl show klex.service -p ActiveState`: `inactive`, `journalctl -u klex`: keine Einträge).
- [ ] Der LED-Streifen der Fotobox leuchtet nach dem Einschalten von selbst mit voller Helligkeit und bleibt gleich hell.
- [x] Die Sicherung läuft: Nach zehn Minuten liegt ein Archiv in `~/klex-backup/`. Bestätigt am 27.11.2026: zehn Minuten nach dem Einschalten lief `klex-backup.service` und schrieb `klex-backup_2026-11-27_181857.tar.gz` (`systemctl list-timers klex-backup.timer`, `journalctl -u klex-backup`, `ls ~/klex-backup`). Weil `data/` noch leer war, enthält es erst die Softwareversion und die Meldungen des Diensts (`tar -tzf ...`).
