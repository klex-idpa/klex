# Schnittstellen kleX

Stand: nach den Sessions S1 bis S4, S6 und S7. Die Schnittstellen sind eingefroren. Wer eine Änderung braucht, meldet sie dem Dirigenten (Session `klex`) und ändert nichts selbst.

Massgebend ist der Code. Dieses Dokument beschreibt, was ein Modul vom anderen benutzen darf. Eine Beschreibung für Leser ausserhalb der Entwicklung steht in `docs/softwarebeschreibung.md`.

## 1. Überblick

### Module und Besitz

| Paket | Inhalt | Gebaut von |
|---|---|---|
| `klex/config.py` | alle Einstellungen | S1; jede Session hat nur ihre eigene Gruppe ergänzt |
| `klex/hal/interfaces.py`, `factory.py`, `clock.py`, `pump_calibration.py` | Hardware-Schnittstellen | S1, eingefroren |
| `klex/hal/sim/` | simuliertes Gerät | S1 |
| `klex/hal/real/` | echte Treiber | S6 |
| `klex/color/lab.py`, `mix.py`, `reference.py` | Farbmathematik, Volumen, Referenzkarte | S1, eingefroren |
| `klex/color/model.py`, `optimizer.py`, `sensor_calibration.py` | Schnittstellen und Fabrikfunktionen | S1 (Typen), S3 (Fabrikfunktionen, `predict_volumes`, geänderte Bedeutung von `Recipe`) |
| `klex/color/absorption.py`, `neural.py`, `training.py`, `recipe.py`, `spectral.py` | Mischmodelle, Training und Vergleich, Optimierer, Sensorkalibrierung | S3 |
| `klex/vision/api.py` | Schnittstelle Bildverarbeitung | S1 (Typen eingefroren), S2 (`create_vision`) |
| `klex/vision/capture.py`, `calibration.py`, `dominant.py`, `pipeline.py`, `repeatability.py` | Aufnahmeeinstellungen, Kamerakalibrierung, dominante Farben, Wiederholbarkeit | S2 |
| `klex/control/state.py` | Zustandsnamen, Endgründe | S1, eingefroren |
| `klex/control/` (Rest) | Zustandsautomat, Abläufe | S4 |
| `klex/api/db.py` | Datenbank | S1, eingefroren |
| `klex/api/` (Rest) | Webserver, Dashboard, CSV-Export | S5 |
| `klex/protokoll/` | Testprotokoll (Kapitel 8) | S7 |
| `tools/`, `deploy/` | Inbetriebnahme je Komponente, Installation, Dienst, WLAN, Sicherung | S0 (`pumpentest.py`), S6 |

Abhängigkeiten laufen nur in eine Richtung: `api` (Webserver) nutzt `control`, `control` nutzt `color`, `vision` und `hal`; `protokoll` nutzt `control` und die Module darunter. Nur `klex/hal/real/` darf Hardware-Bibliotheken importieren. Genauer, so wie es im Code steht:

- `klex/hal/interfaces.py` und `klex/hal/pump_calibration.py` importieren nur `klex.config`.
- `klex.color` importiert aus `klex.hal` nur die Datentypen der Schnittstelle (`SensorReading`, Wellenlängen der Kanäle).
- `klex/hal/sim/` importiert `klex.color` (die simulierte Welt rechnet in Farben), `klex/hal/sim/bench.py` zusätzlich die Typen aus `klex/vision/api.py`.
- `klex/hal/real/camera.py` importiert `klex.vision.capture`: Dort stehen die festen Aufnahmeeinstellungen (F10), die der Treiber setzt und prüft. `capture.py` selbst importiert nur `klex.config`.
- Die Datenbank `klex/api/db.py` ist die unterste Datei von `klex.api`: Sie importiert nur `klex.color` und wird von `klex.control` und `klex.protokoll` benutzt. `klex/color/training.py` bekommt die Datenbank als Argument und importiert sie nur im Befehl `python -m klex.color.training`.

### Einheiten und Konventionen

| Grösse | Einheit und Form |
|---|---|
| Volumen | Milliliter (ml), `float` |
| Zeit, Dauer | Sekunden, `float` |
| Zeitpunkt | `datetime` mit Zeitzone (UTC) |
| Farbe | CIELAB als `Lab(L, a, b)`, Weisspunkt D65, 2-Grad-Normalbeobachter |
| Farbabstand | Delta E 2000 (CIEDE2000) |
| Sensorwerte | Rohzählwerte des AS7341, `float` |
| Kamerabild | `numpy.ndarray`, `uint8`, Form (Höhe, Breite, 3), Reihenfolge RGB |
| sRGB | `float` 0 bis 1, mit dem Namensteil `srgb8` ganzzahlig 0 bis 255 |

**Kanäle.** Die fünf Flüssigkeiten haben die festen Nummern 0 bis 4 in der Reihenfolge von `Settings.channels.names`: 0 Cyan, 1 Magenta, 2 Gelb, 3 Schwarz, 4 Wasser (oder Weiss, Entscheid bei M3). Überall, wo fünf Werte stehen, gilt diese Reihenfolge.

**Volumen im Becher und Rezepte** sind ein Tupel aus fünf `float` in ml (`klex.color.Volumes`). Hilfsfunktionen in `klex.color`: `as_volumes(werte)` prüft und wandelt um, `fractions_of(volumen)` ergibt die Anteile mit Summe 1, `add_volumes(a, b)`, `total_ml(volumen)`.

**Einstellungen.** `klex.config.load_settings()` liefert ein unveränderliches `Settings`-Objekt mit den Gruppen `channels`, `mixing`, `dosing`, `stirring`, `sensor`, `camera`, `vision`, `model`, `selftest`, `control`, `api`, `protokoll`, `wiring`, `paths`. `control` beschreibt Abschnitt 12, `wiring` Abschnitt 2, `api` Abschnitt 13, `protokoll` Abschnitt 14. Jeder als «vorläufig» markierte Wert des Pflichtenhefts steht dort und nirgends sonst. Für Tests: `Settings()` (Standardwerte) und `settings.with_overrides({"mixing": {"max_rounds": 3}})`.

| Wichtige Werte | Standard | Anforderung |
|---|---|---|
| `mixing.delta_e_limit` | 5.0 | F42, F46 |
| `mixing.unreachable_delta_e` | 10.0 | F22 |
| `mixing.lightness_offset` | 5.0 | F23 |
| `mixing.first_mix_ml` / `max_volume_ml` | 50.0 / 100.0 ml | F32 |
| `mixing.max_rounds` | 6 | F44 |
| `mixing.max_total_time_s` | 600 s | F44 |
| `mixing.first_mix_max_time_s` | 180 s | Q01 |
| `mixing.min_dose_ml` | 0.2 ml | eigene Annahme: kleinere Mengen werden nicht dosiert |
| `mixing.min_improvement_delta_e` | 0.2 | eigene Annahme: Mindestgewinn einer Korrektur |
| `dosing.nominal_flow_ml_per_s` | 1.0 ml/s | F31, bis eine Kalibrierung vorliegt |
| `dosing.tolerance` | 0.05 | F34 |
| `dosing.calibration_run_s` | 20 s | F53 |
| `dosing.max_run_s` | 150 s | längster erlaubter Pumpenlauf |
| `stirring.stir_time_s` / `settle_time_s` | 10 s / 3 s | F33 |
| `sensor.readings_per_measurement` | 10 | F40 |
| `sensor.timeout_s` / `camera.timeout_s` | 2 s / 3 s | F63 |
| `sensor.repeat_delta_e` | 2.0 | T05 |
| `camera.repeat_delta_e` | 3.0 | F14, T04 |
| `stirring.extra_stir_time_s` / `extra_stir_delta_e` | 10 s / 1.0 | T09 |
| `model.repeat_mix_delta_e` | 3.0 | T17 |
| `vision.max_colours` | 5 | F12 (obere Grenze; eine untere gibt es nicht) |
| `model.train_fraction` | 0.8 | F20 |
| `selftest.targets_per_run` | 3 | F52 |

Pfade (`settings.paths`): `data_dir` (Standard `data/`, über `KLEX_DATA_DIR` änderbar), daraus `database`, `models_dir`, `exports_dir`, `reference_card`, `config_file`. Das Testprotokoll liegt in `data_dir / "protokoll"`.

## 2. Hardware-Abstraktion (`klex.hal`)

Schnittstellen und Simulation: S1. Echte Treiber: S6.

### Gerät erzeugen

```python
from klex.hal import create_hardware

hw = create_hardware(settings)  # wählt nach KLEX_HW: "sim" oder "real"
faults = hw.initialise()  # Liste von Fault, leer wenn alles da ist
```

`KLEX_HW=sim` ist Standard auf jedem Rechner ausser dem Pi, `KLEX_HW=real` auf dem Pi. `create_hardware` schaltet nichts ein (F06).

`Hardware` ist ein Bündel mit den Feldern `clock`, `pumps`, `stirrer`, `sensor`, `camera`, `display`, `estop`, `simulated`.

| Methode | Bedeutung |
|---|---|
| `hw.initialise() -> list[Fault]` | Nimmt alle Komponenten in Betrieb. Aktoren bleiben aus und sind danach **scharf** (dürfen Befehle annehmen), ausser der Not-Aus ist gedrückt oder nicht lesbar. Ist auch der Weg zurück nach einem sicheren Halt: nur auf Quittierung des Benutzers aufrufen (F62). |
| `hw.safe_stop()` | Pumpen und Rührer aus und **entschärft**. Wirft nie, aus jedem Thread aufrufbar (F61, F63). |
| `hw.check() -> list[Fault]` | Fragt jede Komponente ab, ohne etwas zu verändern. Für die Störungsüberwachung (F63). |
| `hw.close()` | Alles aus, Komponenten freigeben. |

Das Bündel verbindet den Not-Aus-Eingang selbst mit `safe_stop()`. Die Steuerung muss den Not-Aus zusätzlich abonnieren, um in den Zustand Abbruch zu wechseln.

### Sicherheitsregeln, die die Schnittstelle selbst durchsetzt

1. **Kein Signal vor der Initialisierung (F06).** Pumpen und Rührer verweigern jeden Einschaltbefehl mit `SafetyViolation`, solange sie nicht scharf sind.
2. **Nur eine Pumpe (F30).** `pumps.run` wirft `SafetyViolation`, wenn bereits eine Pumpe läuft. Es gibt keinen Befehl, der zwei Pumpen startet.
3. **Kein Wiederanlauf (F62).** Nach `safe_stop()` bleiben die Aktoren entschärft, bis `initialise()` erneut aufgerufen wird. Ein Ablauf, der den Halt noch nicht bemerkt hat, kann nichts wieder einschalten.

### Fehler

| Typ | Bedeutung |
|---|---|
| `HardwareFault` | Eine Komponente ist ausgefallen. Trägt `.fault: Fault`. Die Steuerung geht in den sicheren Halt (F63). |
| `SafetyViolation` | Der Aufrufer verlangt etwas Verbotenes (nicht scharf, zweite Pumpe, Sensor oder Kamera vor `initialise()`). Es wurde nichts eingeschaltet. |
| `ValueError` | Ungültiges Argument (unbekannter Kanal, negative oder zu lange Laufzeit). |

`Fault` hat die Felder `component` (`Component`: `pumps`, `stirrer`, `sensor`, `camera`, `display`, `estop`), `kind` (`FaultKind`, siehe unten) und `message` (englischer Text für das Protokoll). `str(fault)` ergibt eine Zeile für Log und Anzeige. Alle Komponenten melden Störungen in dieser einen Form.

| `FaultKind` | Bedeutung |
|---|---|
| `missing` | Die Komponente antwortet gar nicht (fehlt, Bus ohne Antwort, Bibliothek fehlt). |
| `timeout` | Die Komponente antwortet nicht rechtzeitig. |
| `io` | Die Komponente antwortet mit einem Fehler oder mit Unsinn. |
| `stuck` | Nur Pumpen und Rührer: Der Treiber hat versucht, den Ausgang abzuschalten, und konnte das nicht bestätigen. Der Aktor läuft womöglich weiter; nur die Trennung durch den Not-Aus hilft (F60). |

Regeln für `stuck`, gleich für echte und simulierte Treiber:

1. `stuck` genau dann, wenn ein Abschalten versucht wurde und nicht bestätigt werden konnte: beim Ende eines Pumpenlaufs, bei `off()` des Rührers, beim Rückschalten nach einem gescheiterten Einschalten (`run`-Start, `on()`), bei `safe_stop()` (wirft nie, aber `check()` meldet es danach) und bei `initialise()`, wenn der Aktor zu diesem Zeitpunkt an sein könnte (ein Lauf ist im Gang, der Rührer ist ein, oder ein früheres Abschalten ist gescheitert).
2. Danach meldet `check()` bei jedem Aufruf `stuck`, bis ein `initialise()` gelingt. Der Not-Aus allein hebt es nicht auf.
3. Nie `stuck`: eine Komponente, die beim Start fehlt oder nie eingeschaltet war. Ein Ausgang, der nicht reagiert, aber nie ein war und nie abgeschaltet werden musste, ist `io` oder `missing`.
4. `stuck` kann im Simulator nicht mit `inject_fault` erzeugt werden (`ValueError`), sondern folgt aus `jam_output` (Abschnitt 3).

Jede Komponente hat ausserdem: `component`, `initialise()` (wirft `HardwareFault`, wenn sie fehlt), `check() -> Fault | None` (wirft nie), `close()`.

### Uhr (`Clock`)

Alles Warten oberhalb der HAL läuft über `hw.clock`, nie über `time.sleep`. Nur so laufen Tests eines Zehn-Minuten-Vorgangs in Millisekunden.

| Methode | Bedeutung |
|---|---|
| `now() -> float` | Sekunden auf einer monotonen Skala. Nur Differenzen sind sinnvoll (Gesamtzeit F44, Q01). |
| `wall() -> datetime` | Datum und Uhrzeit in UTC für Protokolleinträge. |
| `sleep(seconds, cancel=None) -> bool` | Wartet. `cancel` ist ein `threading.Event`: Wird es gesetzt, endet das Warten sofort mit `False`. Sonst `True`. Für Rühr- und Beruhigungszeit, die ein Abbruch (F05) unterbrechen können muss. |

### Pumpen (`PumpBank`)

| Methode | Bedeutung |
|---|---|
| `run(channel: int, seconds: float) -> PumpRun` | Lässt eine Pumpe `seconds` lang laufen und kehrt erst zurück, wenn sie steht. Ausnahme: Endet der Lauf mit `HardwareFault` der Art `stuck`, liess sich die Pumpe nicht abschalten und läuft womöglich weiter; es gibt kein `PumpRun`, die dosierte Menge ist unbekannt. Bei `missing`, `timeout` und `io` ist die Pumpe danach aus. |
| `safe_stop()` | Alle Pumpen sofort aus, entschärft. Aus jedem Thread. Ein laufendes `run` kehrt zurück. |
| `running() -> int \| None` | Kanal der laufenden Pumpe. |
| `is_armed() -> bool` | Scharf, also zwischen `initialise()` und dem nächsten `safe_stop()`. |

`PumpRun`: `channel`, `requested_s`, `actual_s` (tatsächliche Laufzeit, kürzer bei einem Halt), `completed` (`False`, wenn `safe_stop()` den Lauf beendet hat). Aus `actual_s` berechnet die Steuerung die tatsächlich dosierte Menge, auch nach einem Not-Aus (F61).

Die Pumpe kennt nur Laufzeiten. Die Umrechnung zwischen ml und Sekunden macht `PumpCalibration` (F31):

| Element | Bedeutung |
|---|---|
| `PumpCalibration(flow_ml_per_s, afterflow_ml)` | Je fünf Werte. Modell: Menge = Fördermenge × Zeit + Nachlauf. |
| `PumpCalibration.nominal(settings)` | Ausgangswert ohne Kalibrierung. |
| `seconds_for(channel, volume_ml) -> float` | Laufzeit für eine Menge. |
| `volume_for(channel, seconds) -> float` | Menge eines Laufs inklusive Nachlauf. |
| `with_channel(channel, flow, afterflow=0.0)` | Kopie mit einem neu kalibrierten Kanal (F53). |
| `PumpCalibration.flow_from_run(seconds, measured_ml)` | Fördermenge aus einem Kalibrierlauf (Nachlauf dann 0, er steckt in der Fördermenge). |
| `PumpCalibration.fit_runs([(seconds, ml), ...])` | Fördermenge und Nachlauf aus mehreren Läufen mit verschiedenen Laufzeiten. |
| `to_dict()` / `from_dict()` | Für die Datenbank. |

### Rührer (`Stirrer`)

`on()` (wirft `SafetyViolation`, wenn nicht scharf), `off()` (normales Ausschalten, bleibt scharf; wirft `HardwareFault` der Art `stuck`, wenn das Ausschalten selbst scheitert, der Rührer dreht dann womöglich weiter), `is_on()`, `safe_stop()` (aus und entschärft, wirft nie; scheitert das Ausschalten, meldet `check()` danach `stuck`), `is_armed()`.

### Farbsensor (`ColourSensor`)

| Methode | Bedeutung |
|---|---|
| `set_led(on: bool)` | Eigene Beleuchtung ein oder aus. Aus für den Dunkelwert (F41). |
| `led_is_on() -> bool` | |
| `read() -> SensorReading` | **Eine** Einzelmessung. |

`SensorReading`: `spectral` (acht Werte, Kanäle F1 bis F8 bei 415, 445, 480, 515, 555, 590, 630, 680 nm, siehe `SPECTRAL_WAVELENGTHS_NM`), `clear`, `nir`, `led_on`. `as_array()` ergibt alle zehn Werte in dieser Reihenfolge, `SensorReading.from_array(werte)` die Umkehrung.

Ein Messwert im Sinn von F40 ist der Mittelwert mehrerer Einzelmessungen: `klex.hal.average_readings([sensor.read() for _ in range(n)])` mit `n = settings.sensor.readings_per_measurement`.

### Kamera (`Camera`)

`capture() -> numpy.ndarray`: ein Bild, `uint8`, Form (Höhe, Breite, 3), RGB. Die festen Einstellungen (F10) stehen in `settings.camera`. `klex.vision.capture` (Kapitel 8) macht daraus die Controls und das Bildformat; der Treiber setzt sie bei `initialise()` vor dem ersten Bild und prüft mit `check_metadata`, dass die Kamera sie hält. Die Auflösung des simulierten Bildes ist kleiner als die echte; kein Code darf eine feste Bildgrösse annehmen.

### Statusdisplay (`StatusDisplay`)

`show(status: DisplayStatus)` ersetzt die Anzeige. `DisplayStatus`: `state` (deutscher Zustandsname, ein `State`-Wert), `round` und `max_rounds` (Durchgang als n/max), `delta_e` (letzte Abweichung), `reason` (Grund bei Abbruch oder Störung, deutsch). Alle ausser `state` dürfen `None` sein (F04).

### Not-Aus (`EmergencyStop`)

| Methode | Bedeutung |
|---|---|
| `is_pressed() -> bool` | Zustand des Meldekontakts. Wirft `HardwareFault`, wenn der Eingang nicht lesbar ist. |
| `subscribe(listener) -> unsubscribe` | `listener(pressed: bool)` wird bei jedem Wechsel aufgerufen, beim Drücken und beim Entriegeln. Der Aufruf kann aus einem fremden Thread kommen und muss schnell zurückkehren. Der Rückgabewert meldet den Listener wieder ab. |

Die Trennung der Versorgung erfolgt in der Hardware (F60). Die Software meldet, protokolliert und verhindert den Wiederanlauf.

### Echte Treiber (`klex.hal.real`)

Besitzer: S6. `create_real_hardware(settings)` baut das Gerät für den Raspberry Pi 5. Beim Bauen wird kein Bus geöffnet und kein Pin belegt (F06); das geschieht erst in `initialise()`. Fehlt eine Komponente oder eine Bibliothek, meldet `initialise()` das als `Fault` dieser Komponente, der Rest läuft weiter (F63).

| Komponente | Datei | Baustein und Anschluss | Bibliothek |
|---|---|---|---|
| Pumpen | `pumps.py`, `pca9685.py` | PCA9685 an I2C, fünf Ausgänge, Signal für DFR0523 | smbus2 |
| Rührer | `stirrer.py` | Schaltausgang: GPIO-Pin oder PCA9685-Ausgang mit Dauersignal | gpiozero (lgpio) oder smbus2 |
| Farbsensor | `sensor.py` | AS7341 an I2C | smbus2 |
| Kamera | `camera.py` | Camera Module 3 (IMX708) | picamera2 |
| Statusdisplay | `display.py`, `render.py` | ST7789, 240 x 240, SPI | spidev, gpiozero (lgpio) |
| Not-Aus | `estop.py` | GPIO-Eingang | gpiozero (lgpio) |

Nur `bus.py` und `camera.py` importieren Hardware-Bibliotheken, und erst beim Initialisieren. Jeder Treiber bekommt seinen Bus oder Pin als Argument; die Tests (`tests/test_real_*.py`, `tests/fakes_real.py`) setzen dafür Nachbildungen ein. Auf dem Pi kommen die Bibliotheken aus apt (`deploy/install.sh`), das Extra `hw` in `pyproject.toml` nennt sie nur.

Alle Adressen, Pins und Signalwerte stehen in `settings.wiring`. Es sind Annahmen, bis der Anschlussplan steht; `docs/installation.md` führt auf, was am Gerät zu bestätigen ist.

| Einstellung (`wiring`) | Standard | Bedeutung |
|---|---|---|
| `i2c_bus`, `pca9685_address`, `as7341_address` | 1, 0x40, 0x39 | I2C |
| `pump_pwm_channels` | 0 bis 4 | Ausgang des PCA9685 je Kanal |
| `pump_frame_hz` | 50 | Pulse pro Sekunde |
| `pump_run_pulse_us` | fünfmal 500 | Puls im Lauf; 2500 für eine Pumpe, deren Schlauch andersherum liegt |
| `pump_stop_pulse_us`, `pump_stop_trim_us` | 1500, fünfmal 0 | Stopp-Puls und Korrektur je Kanal |
| `pump_stop_hold_s` | 0.2 | Dauer des Stopp-Pulses nach einem Lauf, danach Ausgang aus |
| `stirrer_output` | `"gpio"` | `"gpio"` (`stirrer_gpio`, 17) oder `"pca9685"` (`stirrer_pca_channel`, 15); `stirrer_active_high` |
| `estop_gpio`, `estop_pressed_is_high`, `estop_pull_up` | 27, ja, ja | Not-Aus-Eingang |
| `estop_poll_s`, `estop_debounce_samples` | 0.01, 3 | Abfrage und Entprellung |
| `display_*` | ST7789, 240 x 240, SPI 0.0, Modus 0, 16 MHz, DC 25, Reset 24, Licht 18 | Display; dazu `display_rotation`, `display_x_offset`, `display_y_offset`, `display_invert` |
| `camera_index`, `camera_tuning_file` | 0, `imx708.json` | Kamera |

**Pumpen.** Ein Ausgang ist ganz aus (kein Puls), solange seine Pumpe nicht läuft, also auch im scharfen Leerlauf und nach `safe_stop()`. Ein Lauf sendet den Lauf-Puls, danach kurz den Stopp-Puls, dann ist der Ausgang wieder aus. `PumpRun.actual_s` zählt nur den Lauf-Puls. Lässt sich ein Ausgang nicht abschalten (I2C-Fehler), meldet `check()` das, bis `initialise()` wieder gelingt.

**Rührer.** Mit `"gpio"` wird der Pin erst bei `initialise()` belegt. Bis dahin hält der Pull-down am Gate des MOSFET den Rührer aus.

**Farbsensor.** `read()` macht zwei Messungen mit zwei Einstellungen des Multiplexers (F1 bis F4, F5 bis F8), Clear und NIR sind der Mittelwert aus beiden. Dauer etwa zweimal die Integrationszeit, mit den Standardwerten 0,1 s. `settings.sensor.gain` ist der Verstärkungsfaktor (0.5 bis 512 in Zweierpotenzen), `atime` und `astep` sind die Registerwerte. Sättigung (eigenes Flag des Sensors oder ein Kanal am Vollausschlag) ist eine Störung der Art `io`.

**Kamera.** Zusätzlich zu Kapitel 8 schaltet der Treiber in der Abstimmungsdatei die beiden vom Bildinhalt abhängigen Teile ab (`rpi.contrast.ce_enable` und `rpi.alsc.n_iter` auf 0), ohne die Datei auf dem Pi zu ändern. `check()` fordert bei laufender Kamera ein Bild an.

**Statusdisplay.** Das Display hat keine Rückleitung: Ein abgezogenes Display ist von einem funktionierenden nicht zu unterscheiden, `check()` meldet nur Fehler von SPI und GPIO. Der Text wird mit OpenCV gezeichnet.

**Not-Aus.** Sichere Polung: Der Meldekontakt ist ein Öffner nach GND, der interne Pull-up zieht den Eingang hoch. Gedrückter Taster und unterbrochene Leitung lesen sich beide als «gedrückt». Der Eingang wird alle 10 ms abgefragt (kein Flankenereignis, das verloren gehen kann); ein Wechsel gilt nach drei gleichen Abfragen. Listener werden aus dem Abfrage-Thread des Treibers aufgerufen (bei `initialise()` aus dem aufrufenden Thread), ohne dass der Treiber dabei eine Sperre hält. Ist der Eingang nicht lesbar, erhalten die Listener «gedrückt», `is_pressed()` wirft `HardwareFault` und `check()` meldet die Störung.

Inbetriebnahme am Gerät: ein Skript je Komponente in `tools/` (`pumpentest.py`, `pumpenbanktest.py`, `sensortest.py`, `kameratest.py`, `displaytest.py`, `notaustest.py`, `ruehrertest.py`), Ablauf in `docs/installation.md`.

## 3. Simuliertes Gerät (`klex.hal.sim`)

Besitzer: S1. Für Tests und Entwicklung aller anderen Sessions.

```python
from klex.hal.sim import create_sim_hardware, SimConfig, ObjectScene, CardScene

hw = create_sim_hardware(settings)  # SimHardware: wie Hardware, zusätzlich hw.world
hw.initialise()
```

Alle simulierten Komponenten lesen und schreiben eine gemeinsame virtuelle Welt `hw.world`.

**Was simuliert wird**

- Becher mit dem Volumen jeder der fünf Flüssigkeiten.
- Flüssigkeiten: Absorption je Sensorkanal, die sich mit den Anteilen addiert (Beer-Lambert). Cyan, Magenta, Gelb und Schwarz färben und dunkeln ab, Wasser verdünnt. Keine echten Ecoline-Daten.
- Pumpen: wahre Fördermenge je Kanal einige Prozent neben dem Nennwert, Nachlauf bei jedem Stopp, Streuung von Lauf zu Lauf.
- Rührer: Frisch dosierte Flüssigkeit ist nicht vermischt, und der Sensor sieht sie falsch. Erst Rühren vermischt. Während des Rührens und kurz danach rauscht die Messung stärker (Beruhigungszeit).
- Sensor: Rauschen, Dunkelwert bei LED aus, Weisswert bei leerem Becher.
- Kamera: Bild eines Gegenstands mit flächigen Farben oder der Referenzkarte, mit Farbfehler (Übersprechen, Weissabgleich, Kennlinie), Randabschattung und Rauschen.
- Not-Aus: trennt die Versorgung von Pumpen und Rührer in der Welt selbst, unabhängig von der Software.

**Optik des Bechers.** Wie aus dem Becherinhalt eine Farbe wird, ist umschaltbar, weil erst die Mischversuche zeigen, wie sich der echte Becher verhält:

| Modus | Verhalten |
|---|---|
| `shares` (Standard) | Die Farbe hängt nur von den Anteilen ab, wie es das Pflichtenheft annimmt. Wasser hellt auf. |
| `path` | Der Sensor blickt von oben durch die ganze Flüssigkeit auf den weissen Boden eines zylindrischen Bechers. Die Absorption hängt von der Menge jedes Farbstoffs im Lichtweg ab. Wasser macht den Becher tiefer, aber nicht heller; Farbe zugeben dunkelt stärker ab als im Modus `shares`. |

Bei genau `mixing.first_mix_ml` im Becher zeigen beide Modi dieselbe Farbe. Auswahl: `SimConfig(optics="path")` beim Erzeugen, oder die Umgebungsvariable `KLEX_SIM_OPTICS=path` für alles, was das Gerät ohne eigene `SimConfig` erzeugt (`create_hardware`, `create_sim_hardware(settings)`). Eine ausdrücklich übergebene `SimConfig` hat Vorrang. So läuft eine ganze Testsuite im anderen Modus: `KLEX_SIM_OPTICS=path uv run pytest`. `hw.world.config.optics` nennt den aktiven Modus. Ein Mischmodell, das nur Anteile kennt, kann den Modus `path` nicht richtig beschreiben; Tests, die Aufhellung durch Wasser voraussetzen, gelten nur für `shares`.

**Ausgang lässt sich nicht abschalten.** `hw.world.jam_output(...)` stellt den schlimmsten Fall der echten Treiber nach (toter Bus, klemmender Schalter): Der Ausgang bleibt, wie er ist, was auch immer die Software befiehlt. Eine laufende Pumpe läuft über ihre Laufzeit hinaus weiter, ein drehender Rührer dreht weiter. Nur der Not-Aus stoppt sie, weil er die Versorgung trennt; nach dem Entriegeln laufen sie wieder an, solange der Ausgang klemmt. Das Verhalten der simulierten Treiber entspricht dem der echten:

| Aufruf bei klemmendem Ausgang | Verhalten |
|---|---|
| `stirrer.off()` | wirft `HardwareFault` (`stuck`); `is_on()` ist danach `False`, obwohl der Rührer dreht |
| `stirrer.on()` | wirft `HardwareFault` (`stuck`): Das Rückschalten nach dem gescheiterten Einschalten scheitert ebenfalls |
| `pumps.run(...)` mit Klemmen während des Laufs | wirft am Ende `HardwareFault` (`stuck`) statt ein `PumpRun` zu liefern; die Pumpe läuft weiter |
| `pumps.run(...)` bei bereits klemmendem Ausgang | wirft `HardwareFault` (`stuck`), nichts läuft an; der Treiber kann «aus» aber nicht bestätigen |
| `safe_stop()` | wirft nie, entschärft, kann aber nicht abschalten |
| `check()` nach einem gescheiterten Abschalten | meldet `stuck` mit dem Text des echten Treibers: `... could not be switched off, the hardware cut-off must be used` |
| `check()` bei klemmendem Ausgang ohne gescheitertes Abschalten | meldet `io` (`the output does not respond`) |
| `initialise()` | wirft `HardwareFault`, der Aktor bleibt entschärft, bis `free_output` und ein neues `initialise()` folgen. Art `stuck`, wenn der Aktor an sein könnte (Lauf im Gang, Rührer ein, früheres Abschalten gescheitert), sonst `io` |

`hw.world.stirrer_turning()` und `hw.world.pump_flowing()` zeigen, was physisch läuft. Eine nur ausgefallene Komponente (`inject_fault`) verhält sich wie bisher: `stirrer.off()` wirft dort nicht.

**Zeit.** Standard ist virtuelle Zeit: Sie läuft nur, wenn jemand `hw.clock.sleep` aufruft, und dann sofort. `KLEX_SIM_SPEED=1` (oder `SimConfig(speed=1.0)`) koppelt sie an die Echtzeit, `10` läuft zehnmal schneller. Das ist für das Dashboard gegen den Simulator gedacht. Mit einem Faktor kann die virtuelle Zeit auf einem ausgelasteten Rechner hinter der Echtzeit zurückbleiben; Mengen und Dauern bleiben trotzdem exakt.

**Steuerung der Welt in Tests**

| Aufruf | Wirkung |
|---|---|
| `hw.world.press_estop()` / `release_estop()` | Not-Aus drücken und entriegeln |
| `hw.world.inject_fault(Component.SENSOR, FaultKind.MISSING)` | Komponente fällt aus (`MISSING`, `TIMEOUT`, `IO`; `STUCK` wird abgelehnt, siehe `jam_output`); `clear_fault(component)` hebt es auf |
| `hw.world.jam_output(Component.STIRRER)` oder `Component.PUMPS` | Ausgang lässt sich nicht mehr schalten (siehe unten); `free_output(component)` hebt es auf, `output_jammed(component)` fragt es ab |
| `hw.clock.call_later(sekunden, funktion)` | Ereignis zu einem späteren virtuellen Zeitpunkt, zum Beispiel Not-Aus mitten in einer Dosierung |
| `hw.clock.advance(sekunden)` | Zeit vergehen lassen |
| `hw.world.empty_cup()` | neuer, leerer Becher (Becherwechsel, F52) |
| `hw.world.fill_cup(volumen, stirred=True)` | von Hand einfüllen, ohne Pumpen |
| `hw.world.place_under_sensor(lab)` | Farbfeld unter den Sensor legen (F41); `None` entfernt es. Leerer Becher ohne Farbfeld ist der weisse Untergrund. |
| `hw.world.scene = ObjectScene(((lab, anteil), ...))` | Gegenstand in der Fotobox |
| `hw.world.scene = CardScene(karte)` | Referenzkarte in der Fotobox, bildfüllend |
| `hw.world.cup_volumes()`, `total_volume()`, `true_lab()`, `unmixed_share()` | Wahrheit zum Vergleich: wahre Volumen, wahre Farbe bei perfekter Vermischung, unvermischter Anteil |
| `hw.world.pump_flowing()`, `stirrer_turning()` | was physisch gerade läuft |
| `hw.display.current`, `hw.display.history` | was das Display zeigt und gezeigt hat |

`klex.hal.sim.bench` enthält Abkürzungen für Tests: `calibrate_pumps(hw)`, `calibrate_sensor(hw, calibrator, card)`, `calibrate_camera(hw, vision, card)`, `dose(hw, calibration, volumes)`, `stir_and_settle(hw)`, `measure(hw)`, `measure_lab(hw, calibrator, calibration)`. Das sind keine Produktabläufe; die stehen in `klex.control` (Abschnitt 12).

Vorführung der Hardware-Abstraktion allein: `uv run python -m klex.hal.sim.demo`. Vorführung des ganzen Geräts mit Steuerung: `uv run python -m klex.control.demo`.

## 4. Farbmathematik (`klex.color`)

Besitzer: S1, eingefroren.

**Weisspunkt und Beobachter: D65, CIE 1931 2 Grad, überall.** D65 ist der Weisspunkt von sRGB, deshalb braucht die Eingabe als Hex oder RGB (F13) keine Farbanpassung. Herstellerwerte der Referenzkarte, die für D50 angegeben sind, werden einmal mit `adapt_d50_to_d65` umgerechnet.

| Element | Bedeutung |
|---|---|
| `Lab(L, a, b)` | unveränderlicher CIELAB-Wert |
| `Lab.from_hex("#rrggbb")`, `from_srgb8((r, g, b))`, `from_srgb((r, g, b))`, `from_array(werte)` | Eingabe (F13); ungültige Eingabe wirft `ValueError` |
| `lab.to_hex()`, `to_srgb8()`, `to_srgb()` | nächste darstellbare Farbe für das Dashboard |
| `lab.as_tuple()`, `as_array()` | |
| `lab.in_srgb_gamut()` | ob die Farbe am Bildschirm darstellbar ist |
| `lab.lighter(offset)` | L erhöht, höchstens 100 (F23) |
| `lab.delta_e(other)` / `delta_e_2000(a, b) -> float` | Delta E 2000 mit `colour-science` (F42) |
| `delta_e_2000_many(a, b) -> ndarray` | dasselbe für Felder der Form (..., 3) |
| `srgb_to_lab`, `lab_to_srgb`, `adapt_d50_to_d65` | Umrechnungen für Felder |

**Referenz** (`klex.color.reference`): `ReferenceCard` mit `Patch(name, lab)`, Felder zeilenweise von links oben. `load_reference_card(settings)` lädt `data/referenzkarte.json`, sonst die Nennwerte des ColorChecker Classic (`default_card()`). Kamera und Sensor werden gegen dieselbe Referenz kalibriert (F11, F41).

| Element | Bedeutung |
|---|---|
| `name`, `rows`, `columns` | Bezeichnung und Raster |
| `patches` | die Felder **am Arbeitsweisspunkt D65**. Nur diese Werte verwendet die übrige Software (`card.labs()` als Feld (n, 3)). |
| `illuminant` | Lichtart, für die der Hersteller die Werte angibt: `"D65"` (Standard) oder `"D50"` |
| `observer` | Beobachter der Herstellerwerte: `"2"` (Standard) oder `"10"` |
| `stated_patches` | die Herstellerwerte, falls sie nicht für D65 gelten, sonst `None` |
| `stated_for` | Text für Dokumente und Dashboard, zum Beispiel `"D50, 10°"` |
| `observer_matches` | `False`, wenn die Werte für den 10-Grad-Beobachter angegeben sind |
| `is_list` | `True` bei einer einfachen Liste einzelner Felder (`rows == 1`) statt einer Karte mit Raster |
| `ReferenceCard.from_stated(name, rows, columns, stated, illuminant, observer)` | baut die Referenz aus den Werten, wie der Hersteller sie angibt |
| `to_dict()` / `from_dict()`, `save(path)` / `load(path)` | Dateiformat |
| `cell_box(index, breite, höhe)` | Bildausschnitt eines Felds, wenn die Karte das Bild füllt. Wirft `ValueError` bei einer Liste (`is_list`), denn eine Liste hat keine Anordnung. |

Lichtart und Beobachter:

- **D50** wird beim Lesen der Datei einmal nach D65 umgerechnet (Bradford, wie `adapt_d50_to_d65`). Die Datei behält die Herstellerwerte: Lesen und Schreiben rechnet nie doppelt um. Direkt im Konstruktor sind D50-Werte nicht erlaubt (`ValueError`), dafür ist `from_stated` da.
- **10 Grad** lässt sich ohne die Spektren der Felder nicht exakt auf 2 Grad umrechnen. Die Werte werden angenommen und **nicht** umgerechnet; bei D50 wird nur der Weisspunkt angepasst (mit den Weisspunkten des 10-Grad-Beobachters). `observer` und `observer_matches` legen das offen, damit Dokumente und Dashboard sagen können, dass die Referenz für 10 Grad angegeben ist. Jedes Delta E gegen eine solche Referenz enthält diesen Unterschied.
- Andere Lichtarten oder Beobachter werden mit `ValueError` abgelehnt.

Dateiformat von `data/referenzkarte.json`. `illuminant` und `observer` dürfen fehlen, dann gelten D65 und 2 Grad; ältere Dateien bleiben gültig:

```json
{
  "name": "Farbkarte XY",
  "rows": 4,
  "columns": 6,
  "illuminant": "D50",
  "observer": "2",
  "patches": [{"name": "dark skin", "lab": [37.99, 13.56, 14.06]}]
}
```

Eine Liste einzelner Farbfelder hat `"rows": 1` und `"columns"` gleich der Anzahl Felder.

## 5. Mischmodell (`klex.color.model`)

Schnittstelle: S1. Umsetzung und Erweiterung um `predict_volumes`: S3.

```python
model = create_mixing_model(settings)  # im Betrieb verwendetes Modell
lab = model.predict_volumes(cup_ml)  # Farbe des Becherinhalts
```

**Die Eingabe ist der Becherinhalt in ml, nicht nur die Anteile.** Der Sensor blickt von oben durch die Flüssigkeit auf den weissen Becherboden. Ob die Farbe von den Anteilen abhängt oder von der Menge Farbstoff im Lichtweg (dann hellt Wasser nicht auf), entscheiden erst die Messdaten des echten Geräts. Wer das Modell fragt, übergibt deshalb immer die fünf Volumen.

| Element | Bedeutung |
|---|---|
| `model.name: str` | Kennung der Variante: `"absorption"` oder `"neural-net"` |
| `model.fitted: bool` | `False`, solange das Modell nicht aus Datenpunkten erstellt wurde |
| `model.predict_volumes(volumes_ml) -> Lab` | Farbe eines Becherinhalts, fünf Volumen in ml (F20). Leerer Becher ergibt Weiss. |
| `model.predict_volumes_many(volumes_ml) -> ndarray` | Feld (n, 5) ergibt Feld (n, 3) mit L, a, b |
| `model.predict(fractions) -> Lab`, `predict_many` | wie bisher mit fünf Anteilen (Summe 1). Antwortet für einen Becher mit `mixing.first_mix_ml`. Nur für Aufrufer, die kein Volumen kennen. |
| `model.fit(points) -> FitReport` | Modell aus Datenpunkten erstellen; Rückgabe ist die Güte auf diesen Punkten. Weniger als fünf Punkte werfen `ValueError`. |
| `model.save(path)` / `Klasse.load(path)` | speichern und laden (lesbares JSON) |
| `load_model(path) -> MixingModel` | lädt eine Datei beider Varianten; die Datei nennt ihre Variante |
| `evaluate_model(model, points) -> FitReport` | Güte auf beliebigen Punkten, rechnet mit den Volumen der Punkte (T06) |

`DataPoint`: `volumes_ml` (gesamter Becherinhalt zum Zeitpunkt der Messung, fünf Werte in ml), `lab` (gemessene Farbe), `channels` (dieselbe Messung als zehn normierte Sensorwerte von 0 bis 1 aus `SensorCalibrator.normalise`, oder `None`). `point.fractions()` ergibt die Anteile. **Datenpunkte immer mit `channels` speichern**, wenn ein Sensorwert vorliegt: Das Absorptionsmodell rechnet auf den Kanälen.

`FitReport`: `n_points`, `mean_delta_e`, `max_delta_e`.

`create_mixing_model(settings)` lädt `settings.paths.models_dir / "mischmodell.json"`. Das ist die Variante, die der Vergleich gewählt hat (F24). Ohne Datei liefert die Funktion ein Absorptionsmodell mit geschätzten Koeffizienten (`fitted == False`), damit die Abläufe vor der ersten Datenerfassung ausprobiert werden können. Eine Datei mit unbekannter Variante wirft `ValueError`.

### Die zwei Varianten (F24)

**Lineares Absorptionsmodell** (`klex.color.absorption.AbsorptionModel`, Hauptvariante). Pro Spektralkanal des Sensors ist die Absorbanz (negativer Logarithmus des normierten Kanalwerts) eine lineare Funktion des Becherinhalts. Die Koeffizienten werden je Kanal mit nichtnegativer Ausgleichsrechnung bestimmt, gewichtet mit dem gemessenen Kanalwert, weil der Logarithmus das Rauschen dunkler Kanäle vergrössert. Die acht vorhergesagten Kanalwerte gehen durch die Matrix der Sensorkalibrierung nach CIELAB.

Das Modell hat zwei Terme, und die Anpassung entscheidet, welcher gilt (`model.behaviour`):

| `behaviour` | Absorbanz hängt ab von | Wasser |
|---|---|---|
| `shares` | den Anteilen der Flüssigkeiten | hellt auf |
| `path` | der Menge jeder Flüssigkeit im Lichtweg (Koeffizient je 100 ml) | hellt nicht auf |
| `both` | der Summe beider Terme | teilweise |

Die Wahl fällt durch Kreuzvalidierung: Jeder Kandidat wird ohne einen Fünftel der Punkte angepasst und an genau diesen geprüft. `both` gewinnt nur, wenn es deutlich besser ist als der bessere einzelne Term. Sind alle Becher gleich voll, lassen sich die Verhalten nicht unterscheiden; dann gilt `shares`, wie es das Pflichtenheft annimmt. Die Datenerfassung muss deshalb verschieden volle Becher und Zugaben von reinem Wasser enthalten (siehe `collection_plan`).

`AbsorptionModel.fit(points, calibration=None)`: Mit `calibration` (der Sensorkalibrierung, mit der die Punkte gemessen wurden) wird deren Matrix verwendet. Ohne sie wird die Matrix aus den Punkten selbst zurückgewonnen. Punkte ohne `channels` gehen nicht in die lineare Anpassung ein; sie werden in einem zweiten Schritt genutzt, der die Koeffizienten an die gemessenen Farben angleicht. Nach einer neuen Sensorkalibrierung sind alte Datenpunkte und das Modell nicht mehr gültig (Q02).

**Neuronales Netz** (`klex.color.neural.NeuralModel`). Eine verdeckte Schicht (`model.mlp_hidden_units`, Standard 12, tanh) vom Becherinhalt (Anteile und Mengen) auf die drei CIELAB-Werte, trainiert mit `MLPRegressor` von scikit-learn, Gewichtsdämpfung `model.mlp_alpha`. Fünf Netze mit verschiedenen Startwerten werden gemittelt. Ein nicht trainiertes Netz wirft bei `predict` `ValueError`.

### Training, Vergleich und Auswahl (`klex.color.training`, F20, F24, T06)

```
uv run python -m klex.color.training                    # Datenpunkte und Durchgänge beendeter Vorgänge
uv run python -m klex.color.training --nur-datenpunkte  # nur Datenpunkte aus F51
```

Der Befehl liest die Datenbank, teilt die Punkte in Training und Prüfung, passt beide Varianten an, speichert die bessere als `data/models/mischmodell.json` und schreibt den Vergleich für das Testprotokoll nach `data/exports/modellvergleich.md` (Text) und `modellvergleich.json` (Zahlen).

| Funktion | Bedeutung |
|---|---|
| `refit_model(db, settings, include_runs=True, save=True) -> (Comparison, MixingModel)` | dasselbe aus dem Code. **Für S4:** aufrufen, wenn neue Durchgänge ins Modell einfliessen sollen (Risikotabelle 7.3), danach `create_mixing_model` und `create_optimizer` neu aufrufen. Nicht während eines laufenden Vorgangs. Wirft `ValueError` bei zu wenig Punkten (`model.min_data_points`, Standard 10). |
| `collect_points(db, include_runs=True) -> (points, series)` | alle Datenpunkte (F51) und jeder gemessene Durchgang eines beendeten Vorgangs als Datenpunkt (Becherinhalt `cup_ml`, Farbe `measured`, ohne Kanäle, Serie `run-<id>`) |
| `compare_models(points, settings, series=None, calibration=None) -> (Comparison, MixingModel)` | Aufteilung, beide Varianten, Auswahl. Das zurückgegebene Modell ist die gewählte Variante, neu angepasst mit allen Punkten. |
| `split_points(points, series, train_fraction, seed)` | Aufteilung nach `model.train_fraction` und `model.split_seed`. Ab fünf Bechern (Serien) kommen alle Punkte eines Bechers in denselben Teil, weil kumulative Punkte eines Bechers einander ähnlich sind. |
| `write_report(comparison, directory)` | schreibt die beiden Berichtsdateien |
| `collection_plan(settings, cups=10, steps=5, seed=0) -> list[list[Volumes]]` | **Für S4:** Rezepte für die Datenerfassung (F51), je Becher eine Liste von Zugaben. Jede Farbe kommt einzeln in Wasser vor, die Becher werden verschieden voll, einzelne Schritte geben nur Wasser zu. Nie mehr als `mixing.max_volume_ml` je Becher. |

`Comparison`: `created_at`, `n_points`, `n_train`, `n_test`, `n_without_channels`, `split` (`"series"` oder `"points"`), `seed`, `variants` (je `name`, `train`, `test` als `FitReport`, `note`), `chosen`, `to_dict()`, `to_markdown()`. Gewählt wird die Variante mit dem kleineren mittleren Delta E auf den Prüfdaten (F24).

`klex.color.training` importiert `klex.api.db` nur innerhalb des Befehls; die Funktionen bekommen die Datenbank als Argument.

## 6. Optimierer (`klex.color.optimizer`)

Schnittstelle: S1. Umsetzung: S3 (`klex.color.recipe.ModelOptimizer`).

```python
optimizer = create_optimizer(model, settings)
recipe = optimizer.first_recipe(target)  # F21, F22, F23
correction = optimizer.correction(target, cup_ml, measured)  # F43, F44
```

Beide Fragen löst `scipy.optimize.minimize` (SLSQP) mit Delta E 2000 zwischen Vorhersage und Ziel als Zielfunktion. Das Problem ist nicht konvex: Zuerst werden `mixing.optimizer_candidates` (2000) feste Zufallsmischungen bewertet, die besten `mixing.optimizer_starts` (6) sind die Startpunkte. Dieselbe Frage ergibt dieselbe Antwort. Eine Flüssigkeit wird entweder weggelassen oder mit mindestens `mixing.min_dose_ml` dosiert. Flüssigkeiten, die fast nichts beitragen, lässt der Optimierer weg (jeder Pumpenlauf hat einen eigenen Fehler).

`Recipe` (Bedeutung von `expected_delta_e` und `reachable` gegenüber S1 geändert, Entscheid des Dirigenten):

| Feld | Bedeutung |
|---|---|
| `target` | gewünschte Zielfarbe |
| `aimed_at` | aufgehellte Zielfarbe, auf die die Erstmischung gerechnet wurde (F23) |
| `volumes_ml` | fünf Mengen in ml, keine negativ, Summe = `mixing.first_mix_ml` (F21, F32) |
| `predicted` | Vorhersage des Modells für dieses Rezept |
| `expected_delta_e` | **Die «erwartete Abweichung» für die Anzeige vor dem Start (F22):** das kleinste Delta E zur echten Zielfarbe, das das Modell mit irgendeiner Mischung erreicht. Enthält die Aufhellung nicht. |
| `reachable` | `expected_delta_e <= mixing.unreachable_delta_e`. Bei `False` wird der Vorgang nicht gestartet. |
| `delta_e_to_target` | Delta E zwischen `predicted` und `target`. Enthält die gewollte Aufhellung: Das ist, was die erste Messung etwa zeigen sollte. |
| `first_mix_delta_e` | neu: Delta E zwischen `predicted` und `aimed_at`, also wie gut die Erstmischung die aufgehellte Farbe trifft |

Das Rezept wird auch dann geliefert, wenn die Zielfarbe nicht erreichbar ist, damit das Dashboard die Abweichung zeigen kann. Bei der Standardaufhellung (L + 5) liegt die Erstmischung im Simulator meist schon unter dem Grenzwert von Delta E 5.

`correction(target, cup_ml, measured=None)`: `cup_ml` ist der bisher dosierte Becherinhalt, `measured` die letzte Messung davon. Die Lücke zwischen Vorhersage und Messung des aktuellen Bechers wird auf die Vorhersage nach der Zugabe übertragen: Was das Modell für diesen Becher falsch sagt, sagt es auch für denselben Becher mit etwas mehr darin falsch. Ohne `measured` rechnet der Optimierer mit der Vorhersage allein.

`Correction`:

| Feld | Bedeutung |
|---|---|
| `additions_ml` | fünf Zugaben in ml, nie negativ, jede 0 oder mindestens `mixing.min_dose_ml`; Becherinhalt plus Zugaben überschreitet `mixing.max_volume_ml` nie (F43) |
| `predicted` | erwartete Farbe nach der Zugabe (mit der übertragenen Lücke) |
| `expected_delta_e` | erwartetes Delta E zur Zielfarbe nach der Zugabe |
| `current_delta_e` | Delta E zur Zielfarbe vor der Zugabe |
| `improves` | `False`: Keine Zugabe innerhalb der Volumengrenze verbessert das erwartete Delta E um mindestens `mixing.min_improvement_delta_e`. Dann sind alle Zugaben 0, und der Kreislauf endet mit `EndReason.NO_IMPROVEMENT` (F44). |

Von zwei gleich guten Zugaben wählt der Optimierer die kleinere: `mixing.volume_penalty_delta_e` (2.0) ist, was das Füllen des ganzen Bechers in Delta E kosten darf. So bleibt Volumen für spätere Durchgänge.

Eigene Annahmen, nicht aus dem Pflichtenheft, alle in `klex/config.py`: `mixing.min_dose_ml`, `mixing.min_improvement_delta_e`, `mixing.optimizer_starts`, `mixing.optimizer_candidates`, `mixing.volume_penalty_delta_e`, `model.split_seed`, `model.min_data_points`, `model.mlp_hidden_units`, `model.mlp_alpha`, `sensor.calibration_ridge`.

## 7. Sensorkalibrierung (`klex.color.sensor_calibration`)

Schnittstelle: S1. Umsetzung: S3 (`klex.color.spectral.SpectralSensorCalibrator`).

```python
calibrator = create_sensor_calibrator(settings)
calibration = calibrator.calibrate(dark, white, patches)  # F41
lab = calibrator.to_lab(reading, calibration)
```

| Element | Bedeutung |
|---|---|
| `calibrate(dark, white, patches) -> SensorCalibration` | `dark`: Messwert mit LED aus. `white`: LED ein, weisser Untergrund. `patches`: Liste von (Messwert, Herstellerwert als `Lab`) je Farbfeld an der Messposition. Jeder Messwert ist bereits ein Mittelwert (F40). Weniger als drei Felder oder ein Weisswert, der nicht heller ist als der Dunkelwert, werfen `ValueError`. |
| `normalise(reading, calibration) -> ndarray` | zehn Werte, 0 für dunkel und 1 für weiss: (roh − dunkel) / (weiss − dunkel) |
| `to_lab(reading, calibration) -> Lab` | Farbe eines Messwerts. Eine Kalibrierung mit anderer `method` wirft `ValueError`. |

`SensorCalibration` ist reine Daten: `method` (`"spectral-xyz-lsq"`), `dark`, `white` (je zehn Rohwerte), `matrix` (3 × 8: normierte Spektralkanäle F1 bis F8 nach XYZ), `n_patches`, `residual_delta_e` (mittleres Delta E 2000 auf den Kalibrierfeldern, der Restfehler für das Dashboard), `to_dict()` / `from_dict()` für die Datenbank.

Verfahren: Die acht normierten Spektralkanäle gehen durch eine Matrix nach XYZ und von dort nach CIELAB (D65), also auf dieselbe Skala wie die Kamera, die gegen dieselbe Karte kalibriert wird. Die Matrix entsteht in zwei Stufen: zuerst kleinste Quadrate in XYZ, dann eine Verfeinerung, die den Fehler in CIELAB minimiert (ein XYZ-Fehler gewichtet helle Felder zu stark). Beide Stufen ziehen die Matrix leicht zu der eines idealen Sensors (`sensor.calibration_ridge`). Das hält die Matrix ruhig, macht die Kalibrierung auch mit wenigen Feldern möglich und hilft bei Flüssigkeiten, deren Spektren anders aussehen als die der Kartenfelder. Die Kanäle Clear und NIR werden normiert, aber nicht für die Farbe verwendet.

Alte Kalibrierungen des Platzhalters (`method == "placeholder-spectral-xyz"`) sind nicht mehr lesbar; der Sensor muss neu kalibriert werden.

## 8. Bildverarbeitung (`klex.vision`)

Schnittstelle: S1. Umsetzung: S2.

```python
vision = create_vision(settings)
calibration = vision.calibrate(frame, card)  # F11
colours = vision.dominant_colours(frame, calibration)  # F12
```

| Element | Bedeutung |
|---|---|
| `calibrate(frame, card) -> CameraCalibration` | Korrektur aus einem Bild einer Referenzkarte mit Raster. Wirft `CalibrationError` (ein `ValueError`), wenn die Karte nicht auswertbar ist (Gründe siehe unten). Für einzelne Farbfelder (Farbfächer) siehe «Kalibrierung aus Einzelfeldern». |
| `to_lab(pixels, calibration) -> ndarray` | Kamera-RGB (`uint8`, Form (..., 3)) nach CIELAB, gleiche Form. Ohne Ausgleich des Randabfalls, weil die Bildpunkte keinen Ort haben. |
| `dominant_colours(frame, calibration) -> list[DominantColour]` | die dominanten Farben des Gegenstands, ohne den Boden der Fotobox: so viele, wie der Gegenstand hat, höchstens `vision.max_colours` (5). Ein einfarbiger Gegenstand ergibt eine Farbe. **Leere Liste, wenn kein Gegenstand in der Box liegt.** |

`DominantColour`: `lab`, `share` (Anteil an den Bildpunkten **des Gegenstands**, 0 bis 1; die Summe ist 1 abzüglich verworfener Kleinstflächen).

`CameraCalibration` ist reine Daten: `method`, `matrix`, `card` (Name der Karte), `n_patches` (ausgewertete Felder), `residual_delta_e` (mittleres Delta E 2000 auf diesen Feldern), `to_dict()` / `from_dict()`. Sie wird mit `CalibrationKind.CAMERA` und Datum gespeichert (F53). Eine Kalibrierung des früheren Platzhalters (`method = "placeholder-linear-xyz"`) wird mit `ValueError` abgelehnt: neu kalibrieren.

Das Objekt aus `create_vision` (`klex.vision.pipeline.KlexVision`) bietet über die eingefrorene Schnittstelle hinaus:

| Element | Bedeutung |
|---|---|
| `calibration_report(frame, card) -> CalibrationReport` | dieselbe Kalibrierung mit Restabweichung pro Farbfeld, für die Anzeige im Dashboard und das Testprotokoll (F11) |
| `compare_forms(frame, card) -> list[FormResult]` | alle Korrekturformen auf demselben Bild, beste zuerst (Grundlage des Entscheids unten) |
| `start_patch_calibration(reference) -> PatchCalibrator` | Kalibrierung aus Einzelfeldern beginnen, ein Bild pro Farbfeld (siehe unten) |
| `calibrate_patches(captures, reference, flat=None) -> CameraCalibration` | dasselbe in einem Aufruf aus einer fertigen Liste von `PatchCapture(frame, lab, name)` |
| `patch_colour(frame, calibration) -> Lab` | CIELAB eines einzelnen Farbfelds am Ort `vision.patch_region` |
| `frame_to_lab(frame, calibration) -> ndarray` | ganzes Bild nach CIELAB, mit Ausgleich des Randabfalls |
| `patch_colours(frame, card, calibration) -> ndarray` | CIELAB jedes Kartenfelds in einem Bild, Form (Felder, 3) |

`CalibrationReport`: `calibration`, `patches` (je Feld `index`, `name`, `nominal`, `measured`, `delta_e`, `holdout_delta_e`; bei einem überbelichteten Feld sind die letzten drei `None`), `gamma`, `falloff`, dazu `mean_delta_e`, `max_delta_e`, `holdout_mean_delta_e`, `holdout_median_delta_e`, `holdout_max_delta_e`. Die drei `holdout_`-Werte sind `None`, wenn zu wenige Felder da sind, um welche auszulassen.

### Feste Aufnahmeeinstellungen (F10), verbindlich für S6

Alle Werte stehen in `settings.camera`. `klex.vision.capture` macht daraus genau das, was der Treiber setzen muss, ohne eine Kamerabibliothek zu importieren:

```python
from klex.vision.capture import capture_controls, stream_configuration, check_metadata

picam2.configure(picam2.create_still_configuration(main=stream_configuration(settings.camera)))
picam2.set_controls(capture_controls(settings.camera))
```

| Control (picamera2) | Wert | Zweck |
|---|---|---|
| `AeEnable` | `False` | keine Belichtungsautomatik |
| `ExposureTime` | `camera.exposure_us` (20000) | feste Belichtungszeit in Mikrosekunden |
| `AnalogueGain` | `camera.analogue_gain` (1.0) | feste Verstärkung |
| `FrameDurationLimits` | zweimal `camera.frame_duration_us` (33333) | feste Bilddauer, sonst darf der Treiber die Belichtung kürzen |
| `AwbEnable` | `False` | kein automatischer Weissabgleich |
| `ColourGains` | `camera.colour_gains` (1.8, 1.6) | feste Verstärkung Rot und Blau |
| `AfMode` | `0` (manuell) | kein Autofokus |
| `LensPosition` | `camera.lens_position` (8.0 Dioptrien, 12,5 cm) | fester Fokus |
| `Brightness`, `Contrast`, `Saturation`, `Sharpness` | 0.0, 1.0, 1.0, 1.0 | Bildabstimmung neutral festgelegt |
| `NoiseReductionMode` | `camera.noise_reduction` (0, aus) | keine vom Bildinhalt abhängige Glättung |

Was S6 zusätzlich einhalten muss:

1. **Reihenfolge RGB.** Das Format ist `"BGR888"` (`PIXEL_FORMAT`): picamera2 liefert damit ein Feld in der Reihenfolge R, G, B. `"RGB888"` würde Rot und Blau vertauschen. Von S6 im Handbuch «The Picamera2 Library» nachgelesen (Abschnitt 4.2.2 und Anhang A: BGR888 «ordered [R, G, B]»).
2. **Einschwingen.** Nach dem Start die ersten `camera.settle_frames` (8) Bilder verwerfen. Laut Handbuch (Abschnitt 5.1.2) gelten Controls, die vor `start()` gesetzt werden, schon ab dem ersten Bild; das Verwerfen ist eine Reserve und kostet beim Start etwa 0,3 s.
3. **Kontrolle.** `check_metadata(metadata, settings.camera)` vergleicht die Metadaten eines Bilds (`ExposureTime`, `AnalogueGain`, `ColourGains`, `LensPosition`) mit der Konfiguration (Toleranz `camera.control_tolerance`, 5 %) und gibt die Abweichungen als Liste zurück. Eine nicht leere Liste bei `initialise()` ist eine Störung der Kamera (`FaultKind.IO`).
4. **Adaptive Bildverarbeitung.** Die Abstimmungsdatei der Kamera (`imx708.json`, auf dem Pi 5 unter `pisp`) enthält zwei Teile, die dem Bildinhalt folgen und keine Controls sind: die Kontrastanpassung (`rpi.contrast`, `ce_enable`) und die nachgeführte Randabschattung (`rpi.alsc`, `n_iter`). Beide Schlüssel hat S6 in der Datei der Raspberry-Pi-Version von libcamera nachgesehen. Der Treiber lädt die Datei, setzt beide auf 0 und übergibt sie der Kamera; fehlt einer der Schlüssel, ist das eine Störung der Kamera. Am Pi zu bestätigen: dass `n_iter = 0` die Nachführung wirklich abschaltet (`tools/kameratest.py` vergleicht drei Bilder), dass alle Controls der Tabelle auf dem Pi 5 angenommen werden und dass `AfMode` als Zahl `0` genügt.
5. Die Werte selbst (Belichtung, Farbverstärkung, Fokus) sind Platzhalter, bis die Fotobox steht: so einstellen, dass das weisse Feld der Karte in keinem Kanal über etwa 240 liegt. Nach jeder Änderung neu kalibrieren (Q02).

### Kalibrierung (F11)

Ablauf: Karte in die Fotobox, ein Bild, `calibrate`.

1. **Felder finden.** Die Karte liegt an einem festen Ort. `vision.card_region` gibt ihn als Anteil des Bilds an (links, oben, rechts, unten; Standard ganzes Bild, wie im Simulator). Das Raster kommt aus `card.rows` und `card.columns`. Es gibt keine Kartenerkennung.
2. **Mittelwert pro Feld.** Vom inneren Teil jedes Felds (`vision.patch_inset`, je 25 % Rand weg) ein gestutzter Mittelwert: die dunkelsten und hellsten 10 % der Bildpunkte (`vision.patch_trim`) zählen nicht, damit Staub und Glanzlichter ihn nicht verschieben.
3. **Ausgleichsrechnung.** Gesucht ist die Korrektur Kamerawert nach CIELAB:
   - Kennlinie: `linear = (wert / 255) ** gamma`
   - Randabfall: `linear / (1 - fx * u² - fy * v²)`, u und v laufen über das Bild von −1 bis 1
   - Matrix 3×3 von linearem RGB nach XYZ, danach Umrechnung nach CIELAB (D65)

   Die neun Matrixwerte, `gamma` und die zwei Faktoren des Randabfalls werden gemeinsam nach der Methode der kleinsten Quadrate bestimmt (`scipy.optimize.least_squares`), mit dem Fehler in CIELAB. Startwert ist die lineare Lösung nach XYZ bei `vision.initial_gamma`.

**Ablage in `CameraCalibration`.** `method = "klex-rgb-xyz-linear"`. `matrix` hat vier Zeilen: Zeilen 1 bis 3 sind die Matrix nach XYZ, Zeile 4 ist `(gamma, fx, fy)`.

**Fehler.** Jede nicht berechenbare Kalibrierung wirft `klex.vision.calibration.CalibrationError`, eine Unterklasse von `ValueError`, mit zwei Attributen: `reason` (maschinenlesbar) und `patch` (Nummer des betroffenen Felds ab 1, sonst `None`). Die englischen Meldungstexte sind unverändert; wer bisher Textteile ausgewertet hat, stellt auf `reason` um.

| `reason` | Bedeutung | `patch` |
|---|---|---|
| `bad_frame` | Bild hat nicht das Format `uint8` (Höhe, Breite, 3); Weissbild überbelichtet | `None` |
| `too_small` | Feld hat weniger als `vision.patch_min_pixels` Bildpunkte (Weissbild: kleiner als das Raster) | Nummer |
| `not_flat` | Feld ist nicht einfarbig (Streuung über `vision.patch_max_std`): Karte oder Farbfeld liegt nicht am eingestellten Ort. Weissbild: Box nicht leer oder ungleichmässig beleuchtet. | Nummer, beim Weissbild `None` |
| `too_few_patches` | zu wenige brauchbare Felder (überbelichtete ab `vision.saturation_level` zählen nicht), oder die Felder liegen farblich zu nah beieinander (zum Beispiel nur Grautöne) | `None` |
| `residual_too_high` | mittlere Restabweichung über `vision.max_calibration_delta_e` (5.0): falsche oder verdrehte Karte, leere Box, falsche Sollwerte | `None` |
| `no_layout` | die Referenz ist eine Liste einzelner Felder (`card.is_list`) und hat kein Raster: `calibrate`, `calibration_report`, `compare_forms(frame, card)`, `patch_colours` und die Wiederholbarkeit mit Kartenbild lehnen sie ab. Stattdessen die Kalibrierung aus Einzelfeldern verwenden. | `None` |

Mindestzahl brauchbarer Felder für die Matrix 3×3: 8 mit Karte (Randabfall wird mitbestimmt), 7 mit Einzelfeldern. Regel: doppelt so viele Gleichungen wie Unbekannte.

**Entscheid über die Form der Korrektur.** Verglichen wurden vier Formen, je mit und ohne Randabfall, nach der Restabweichung auf Feldern, die nicht in die Ausgleichsrechnung eingingen (24 Felder in 6 Gruppen, jede Gruppe einmal ausgelassen). Mittel über zehn simulierte Aufnahmen, Delta E 2000:

| Form | Randabfall | Anpassung, Mittel | ausgelassen, Mittel | ausgelassen, Median | ausgelassen, Maximum |
|---|---|---|---|---|---|
| Matrix 3×3 mit Konstante (`affine`) | ja | 0.50 | 0.58 | 0.42 | 3.37 |
| **Matrix 3×3 (`linear`)** | **ja** | **0.52** | **0.59** | **0.47** | **3.37** |
| Wurzelpolynom, 6 Terme (`root`) | ja | 0.40 | 0.61 | 0.40 | 3.41 |
| Polynom 2. Grades, 9 Terme (`poly2`) | ja | 0.48 | 0.81 | 0.53 | 3.41 |
| Wurzelpolynom | nein | 0.57 | 0.84 | 0.80 | 2.98 |
| Matrix 3×3 | nein | 0.74 | 0.84 | 0.60 | 3.74 |
| Matrix 3×3 mit Konstante | nein | 0.74 | 0.85 | 0.63 | 3.78 |
| Polynom 2. Grades | nein | 0.61 | 0.99 | 0.79 | 3.45 |

Gewählt ist die **Matrix 3×3 mit Randabfall**. Der Randabfall senkt die Abweichung auf ausgelassenen Feldern um rund ein Drittel. Die Formen mit mehr Termen passen die verwendeten Felder besser an, die ausgelassenen aber nicht besser oder schlechter: Sie lernen das Rauschen. Die Konstante bringt 0.01 und ist damit nicht belegt. Das Maximum stammt in allen Zeilen vom Feld «cyan»: Es liegt ausserhalb von sRGB, die simulierte Kamera kann es nicht darstellen. Der Entscheid gilt für den Simulator, dessen Kamera genau eine Matrix und eine Kennlinie hat. **Am Gerät wiederholen:** `vision.compare_forms(bild, karte)` auf einem echten Bild der Karte; Form und Randabfall sind Einstellungen (`vision.correction`, `vision.correct_falloff`), ohne Codeänderung umstellbar.

### Kalibrierung aus Einzelfeldern (F11)

Für eine Referenz ohne Raster, zum Beispiel einen Farbfächer (RAL): Jedes Farbfeld wird einzeln an den Ort gelegt, an dem sonst der Gegenstand liegt, und aufgenommen. Rund 20 bis 24 Felder, verteilt über den Farbraum, mit Weiss, Grautönen und Schwarz. Welche der beiden Kalibrierungen benutzt wird, entscheidet der Aufrufer; das Ergebnis ist in beiden Fällen dieselbe `CameraCalibration` (`method = "klex-rgb-xyz-linear"`, `card` = Name der Referenz), alles danach bleibt gleich.

```python
calibrator = vision.start_patch_calibration("RAL K7")  # Beginn
calibrator.set_flat(hw.camera.capture())  # leere Fotobox, freiwillig, jederzeit
sample = calibrator.add_patch(hw.camera.capture(), patch.name, patch.lab)  # je Farbfeld
report = calibrator.finish()  # Abschluss: CalibrationReport
db.save_calibration(CalibrationKind.CAMERA, report.calibration.to_dict(), at=hw.clock.wall())
```

| Element von `PatchCalibrator` | Bedeutung |
|---|---|
| `set_flat(frame)` | Weissbild: Bild des leeren Bodens oder eines weissen Blatts, liefert den Randabfall. Wirft `CalibrationError` (`not_flat`, `bad_frame`, `too_small`); das bisherige Weissbild bleibt dann gültig. |
| `has_flat` | ob ein Weissbild vorliegt |
| `add_patch(frame, name, lab) -> PatchSample` | wertet das Bild sofort aus und behält nur den Mittelwert. Wirft `CalibrationError` (`not_flat`, `too_small`, `bad_frame`), dann wurde nichts aufgenommen und der Benutzer kann das Feld zurechtrücken. Derselbe `name` noch einmal ersetzt das Feld (Wiederholung). `sample.saturated` ist `True` bei einem überbelichteten Feld: Es bleibt in der Liste, geht aber nicht in die Rechnung ein. |
| `remove_patch(name)` | Feld wieder entfernen |
| `samples` | Felder bisher, in der Reihenfolge der ersten Aufnahme (`index`, `name`, `rgb`, `saturated`) |
| `usable`, `needed`, `can_finish` | Anzahl brauchbarer Felder, Mindestzahl (7), ob `finish` genug Felder hat |
| `finish(holdout=True) -> CalibrationReport` | Ausgleichsrechnung über alle Felder, mit Restabweichung pro Feld. Wirft `CalibrationError` (`too_few_patches`, `residual_too_high`). Der `PatchCalibrator` bleibt danach benutzbar: Felder ergänzen oder ersetzen und erneut abschliessen. |
| `compare_forms() -> list[FormResult]` | Vergleich der Korrekturformen auf den Feldern bisher, für den Entscheid am Gerät |

**Feld finden.** `vision.patch_region` (Standard die mittleren 20 % des Bilds in beiden Richtungen) ist der Bildausschnitt, den ein Farbfeld ganz bedecken muss. Mittelwert und Prüfung «einfarbig» sind dieselben wie bei der Karte. Der Ausschnitt ist am Gerät an den Farbfächer anzupassen.

**Randabfall.** Alle Felder liegen am selben Ort. Dort ist der Randabfall ein einziger fester Faktor, den die Matrix aufnimmt; aus den Feldern lässt er sich nicht bestimmen. Deshalb:

- **Mit Weissbild** (empfohlen): Das Bild wird in `vision.flat_grid` (12 × 8) Blöcke geteilt, die Helligkeit jedes Blocks mit dem angepassten `gamma` linearisiert, und `c · (1 − fx·u² − fy·v²)` daran angepasst. Weicht ein Block um mehr als `vision.flat_max_deviation` (5 %) davon ab, ist das Bild kein Weissbild (`not_flat`). Die Matrix wird mit diesen festen Faktoren gerechnet.
- **Ohne Weissbild:** `fx = fy = 0`. Die Farben stimmen am Ort der Felder; zum Bildrand hin werden sie dunkler gemessen.

Im Simulator: Der Boden der leeren Box ist ohne Weissbild in der Ecke um L 4 dunkler als in der Mitte, mit Weissbild um weniger als 0.1. Die Restabweichung auf ausgelassenen Feldern ist in beiden Fällen 0.57 (gleich wie mit Karte), ein Gegenstand mit drei Farben kommt in beiden Fällen innerhalb Delta E 2 zurück. Ein Bild der leeren Box genügt als Weissbild, solange der Boden sauber und gleichmässig hell ist; sonst ein weisses Blatt einlegen. `vision.correct_falloff = false` schaltet den Ausgleich ganz ab.

**Referenzdaten.** `add_patch` braucht nur Name und CIELAB-Wert, also `Patch(name, lab)` aus `klex.color.reference`. Die Kalibrierung aus Einzelfeldern nimmt Felder aus beiden Arten von Referenz an: aus einer Liste (`card.is_list`, zum Beispiel ein Farbfächer) und aus einer Karte mit Raster, deren Felder einzeln aufgelegt werden. Die Kalibrierung mit einem Kartenbild nimmt nur eine Karte mit Raster an; eine Liste lehnt sie mit `reason = "no_layout"` ab, weil sie sonst als Karte mit einer Zeile gelesen würde. Die Werte stehen auf der kleX-Skala (siehe Kapitel 4).

**Für die Steuerung (S4):** Beginn `vision.start_patch_calibration(name)`, pro Aufnahme `add_patch` (Fehler mit `reason` an den Benutzer, nächstes Feld erst nach Erfolg), freiwillig `set_flat`, Abschluss `finish()` sobald `can_finish`, speichern wie bisher. Die Kalibrierung mit einem Kartenbild (`calibrate`) bleibt daneben bestehen.

### Dominante Farben (F12)

1. Bild auf etwa `vision.analysis_max_pixels` (60000) Bildpunkte verkleinern, Medianfilter (`vision.smoothing_px`) gegen Rauschen, mit Kalibrierung und Randabfall nach CIELAB.
2. **Hintergrund.** Der Gegenstand liegt in der Mitte und ist kleiner als das Bild. Der Bildrand (`vision.border_share`, 4 % der kürzeren Seite) zeigt nur den Boden; sein Median ist die Hintergrundfarbe. Jeder Bildpunkt näher als `vision.background_delta_e` (8.0) an dieser Farbe ist Hintergrund, egal wo er liegt. Einzelne Störpunkte und der Rand des Gegenstands (Mischpunkte) fallen weg. Bleibt weniger als `vision.min_object_share` (0,5 % des Bilds), ist die Box leer: leere Liste.
3. **Gruppieren.** k-means in CIELAB mit `max_colours + vision.extra_clusters` Gruppen (fester Startwert, gleiches Bild ergibt gleiches Ergebnis). Gruppen, die näher als `vision.merge_delta_e` (5.0, gleich dem Grenzwert der Mischung) beieinander liegen, werden zusammengelegt, immer das nächste Paar zuerst. Gruppen unter `vision.min_share` (3 %) fallen weg, höchstens `vision.max_colours` bleiben.
4. **Reihenfolge.** Grösster Anteil zuerst. Farben, deren Anteile sich um weniger als `vision.share_tie` (0.02) unterscheiden, werden nach Helligkeit geordnet (hellere zuerst), damit das Rauschen sie zwischen zwei Aufnahmen nicht vertauscht.

Grenzen: Ein Teil des Gegenstands in der Farbe des Bodens wird nicht erkannt. F12 nennt drei bis fünf Farben; umgesetzt ist die obere Grenze. Eine untere gibt es nicht (die Einstellung `vision.min_colours` ist entfernt): Ein Gegenstand mit weniger als drei Farben liefert so viele, wie er hat, statt aufgeteilter Scheinfarben. Schatten des Gegenstands auf dem Boden kennt der Simulator nicht; ob sie am Gerät als eigene graue Farbe erscheinen, ist dort zu prüfen.

### Wiederholbarkeit (F14, T04)

```python
from klex.vision.repeatability import measure_repeatability

report = measure_repeatability(hw.camera.capture, vision, calibration, card, settings)
report.passed  # grösste Streuung unter camera.repeat_delta_e (3.0)
```

Die Karte liegt in der Fotobox. `camera.repeat_patches` (6) gleichmässig über die Karte verteilte Felder werden `camera.repeat_captures` (5) mal aufgenommen. Pro Feld: Sollwert, Mittelwert, **Streuung** (grösstes Delta E 2000 zwischen zwei Aufnahmen desselben Felds) und **Abweichung** (Delta E zwischen Mittelwert und Sollwert). `report.rows()` liefert die Tabelle, `to_markdown()` den Text für das Testprotokoll, `write_csv(pfad)` die Datei.

Als Skript: `uv run python -m klex.vision.repeatability [--kalibrierung datei.json] [--felder 1 6 ...] [--aufnahmen 5] [--csv t04.csv]`. Ohne `--kalibrierung` wird zuerst neu kalibriert. Rückgabewert 0 bei erfülltem T04, 1 sonst, 2 bei einer Störung. Im Simulator: Streuung rund Delta E 0.5, Abweichung rund 0.5.

## 9. Zustände und Endgründe (`klex.control`)

Besitzer der Namen: S1. Zustandsautomat: S4.

`State` (Werte sind die deutschen Namen aus F03, sie werden so angezeigt): `IDLE` Leerlauf, `CAPTURE` Erfassen, `SELECT` Auswahl, `RECIPE` Rezept, `DOSE` Dosieren, `STIR` Rühren, `MEASURE` Messen, `EVALUATE` Bewerten, `CORRECT` Korrigieren, `DONE` Fertig, `ABORT` Abbruch.

`EndReason` (wird in der Datenbank gespeichert; das Dashboard übersetzt in deutschen Text):

| Wert | Bedeutung | Anforderung |
|---|---|---|
| `reached` | Delta E unter dem Grenzwert | F42 |
| `max_rounds` | maximale Anzahl Durchgänge | F44 |
| `max_volume` | maximales Volumen | F44 |
| `max_time` | maximale Gesamtzeit | F44 |
| `no_improvement` | Verbesserung nur durch Entnahme möglich | F44 |
| `unreachable` | vor dem Start abgelehnt | F22 |
| `user_abort` | Abbruch im Dashboard | F05 |
| `emergency_stop` | Not-Aus | F61 |
| `fault` | Störung | F63 |

## 10. Datenbank (`klex.api.db`)

Besitzer: S1. Nutzer: S4 (schreibt), S5 (liest, CSV-Export F45).

```python
from klex.api.db import Database, CalibrationKind, RunMode, EventKind

db = Database(settings.paths.database)  # legt Datei und Schema an; ":memory:" für Tests
```

SQLite über `sqlite3`. Ein `Database`-Objekt darf von mehreren Threads gemeinsam benutzt werden. Zeitpunkte sind `datetime` mit Zeitzone; ohne Angabe von `at` gilt die aktuelle Zeit. Im Simulator `at=hw.clock.wall()` übergeben, damit die Zeiten zur virtuellen Zeit passen. Die Schemaversion steht in `PRAGMA user_version` (`db.schema_version()`, aktuell 1). Schemaänderungen werden als neuer Eintrag an `_MIGRATIONS` angehängt, bestehende Einträge nie geändert.

### Kalibrierungen (F53)

| Methode | Bedeutung |
|---|---|
| `save_calibration(kind, data, at=None, note="") -> int` | speichert eine Kalibrierung mit Datum. Ältere bleiben erhalten. |
| `latest_calibration(kind) -> CalibrationRecord \| None` | die gültige (neueste) |
| `list_calibrations(kind=None) -> list[CalibrationRecord]` | neueste zuerst |

`kind`: `CalibrationKind.PUMP` (`data` = `PumpCalibration.to_dict()`), `CAMERA` (`CameraCalibration.to_dict()`), `SENSOR` (`SensorCalibration.to_dict()`). `CalibrationRecord`: `id`, `kind`, `created_at`, `data`, `note`.

### Datenpunkte (F51)

| Methode | Bedeutung |
|---|---|
| `add_data_point(point, series, at=None, source="") -> int` | speichert einen `DataPoint` |
| `list_data_points(series=None) -> list[DataPointRecord]` | älteste zuerst |

`series` ist eine frei gewählte Kennung des Bechers: Kumulative Datenpunkte desselben Bechers teilen sie. `DataPointRecord`: `id`, `created_at`, `series`, `point`, `source`.

### Vorgänge und Durchgänge (F45)

| Methode | Bedeutung |
|---|---|
| `start_run(mode, target, target_source="", series=None, at=None) -> int` | neuer Vorgang. `mode`: `RunMode.MIX` oder `RunMode.SELFTEST`. `series` fasst die Vorgänge eines Selbsttests zusammen (F52). |
| `set_run_recipe(run_id, recipe_ml, expected_delta_e)` | Rezept der Erstmischung und erwartete Abweichung |
| `add_round(run_id, number, dosed_ml, cup_ml, measured=None, delta_e=None, outcome=None, at=None) -> int` | ein Durchgang |
| `finish_run(run_id, end_reason, final_delta_e=None, at=None)` | Abschluss mit `EndReason` |
| `get_run(run_id) -> RunRecord`, `list_runs(limit=100, offset=0, series=None)` | neueste zuerst |
| `list_rounds(run_id) -> list[RoundRecord]` | in Reihenfolge der Durchgänge |

`RunRecord`: `id`, `mode`, `series`, `started_at`, `finished_at`, `target`, `target_source`, `recipe_ml`, `expected_delta_e`, `end_reason` (`None`, solange der Vorgang läuft), `final_delta_e`.

`RoundRecord`: `id`, `run_id`, `number` (1 ist die Erstmischung, 2 die erste Korrektur), `created_at`, `dosed_ml` (in diesem Durchgang zugegeben), `cup_ml` (gesamter Becherinhalt danach), `measured` (`None`, wenn vor der Messung abgebrochen wurde), `delta_e`, `outcome` (`EndReason`-Wert, wenn der Vorgang in diesem Durchgang endete, sonst `None`).

Unbekannter Vorgang oder doppelte Durchgangsnummer werfen `DatabaseError`.

### Ereignisprotokoll (F05, F61, F62, F63)

| Methode | Bedeutung |
|---|---|
| `log_event(kind, message, run_id=None, details=None, at=None) -> int` | Eintrag. `message` ist deutscher Text für das Dashboard, `details` ein beliebiges JSON-Objekt (zum Beispiel der eingefrorene Zustand bei Not-Aus). |
| `list_events(limit=100, kind=None, run_id=None) -> list[EventRecord]` | neueste zuerst |

`EventKind`: `emergency_stop`, `fault`, `abort`, `acknowledge`, `info`. `EventRecord`: `id`, `created_at`, `kind`, `message`, `run_id`, `details`.

## 11. Ein Durchgang im Zusammenhang

So greifen die Schnittstellen in einem Mischvorgang ineinander. Das ist eine Lesehilfe, nicht der Ablauf des Produkts: Der steht mit Zuständen, Grenzen und Fehlerbehandlung in `klex/control/mixing.py` (Abschnitt 12).

```python
recipe = optimizer.first_recipe(target)
if not recipe.reachable:
    ...  # F22: nicht starten

cup = (0.0,) * 5
additions = recipe.volumes_ml
for number in range(1, settings.mixing.max_rounds + 1):
    for channel, ml in enumerate(additions):  # F30: nacheinander
        if ml > 0:
            run = hw.pumps.run(channel, pumps.seconds_for(channel, ml))
            dosed[channel] = pumps.volume_for(channel, run.actual_s)  # F31
    cup = add_volumes(cup, dosed)

    hw.stirrer.on()  # F33
    hw.clock.sleep(settings.stirring.stir_time_s, cancel)
    hw.stirrer.off()
    hw.clock.sleep(settings.stirring.settle_time_s, cancel)

    hw.sensor.set_led(True)  # F40
    reading = average_readings([hw.sensor.read() for _ in range(n)])
    measured = calibrator.to_lab(reading, sensor_calibration)
    delta_e = measured.delta_e(target)  # F42
    db.add_round(run_id, number, dosed, cup, measured, delta_e, at=hw.clock.wall())

    if delta_e <= settings.mixing.delta_e_limit:
        ...  # erreicht
    correction = optimizer.correction(target, cup, measured)  # F43
    if not correction.improves:
        ...  # F44
    additions = correction.additions_ml
```

## 12. Steuerung (`klex.control`)

Gebaut von S4. Nutzer: S5 (Webserver und Dashboard) und S7 (Testprotokoll). Dieser Abschnitt ist der Vertrag für beide.

```python
from klex.api.db import Database
from klex.control import Controller, CommandError
from klex.hal import create_hardware

hw = create_hardware(settings)
controller = Controller(settings, hw, Database(settings.paths.database))
status = controller.startup()  # Zustand Leerlauf, nichts bewegt sich (F06)
unsubscribe = controller.subscribe(on_status)
...
controller.shutdown()
```

Der `Controller` besitzt das Hardware-Bündel: Nach `startup()` spricht niemand sonst mit `hw`. Die Datenbank teilt er mit S5 (`controller.db`), S5 liest daraus Protokoll und Kalibrierungen. Bildverarbeitung, Modell, Optimierer und Sensorkalibrierung holt er über die Fabrikfunktionen; für Tests lassen sie sich als Schlüsselwortargumente ersetzen (`optimizer=...`, `vision=...`, `model=...`, `calibrator=...`, `card=...`).

Vorführung: `uv run python -m klex.control.demo [hex]` kalibriert im Simulator Pumpen und Sensor über die geführten Abläufe und fährt einen vollständigen Mischvorgang.

### Lebenszyklus

| Methode | Bedeutung |
|---|---|
| `startup() -> Status` | Hardware initialisieren, gültige Kalibrierungen laden (F53), Arbeits-Thread starten. Danach Zustand Leerlauf. Ist der Not-Aus beim Start gedrückt, wechselt das Gerät sofort in Abbruch. Vorgänge ohne Ende in der Datenbank (Stromausfall) werden als Störung abgeschlossen. |
| `shutdown()` | Aktoren aus, Threads beenden, Hardware freigeben. Die Datenbank bleibt offen. |
| `with Controller(...) as controller:` | ruft beides auf |

Fehlt beim Start eine Komponente, startet die Steuerung trotzdem: Die Störung steht in `status.hardware_faults` und im Ereignisprotokoll, und ein Ablauf, der die Komponente braucht, endet in Abbruch, bevor eine Pumpe läuft.

### Zustandsfolge

Die Zustände sind die aus F03 (Abschnitt 9). Erlaubte Folgen (`klex.control.TRANSITIONS`):

| von | nach |
|---|---|
| Leerlauf | Erfassen, Rezept, Dosieren, Messen |
| Erfassen | Auswahl, Leerlauf |
| Auswahl | Rezept, Erfassen, Leerlauf |
| Rezept | Dosieren, Erfassen, Leerlauf |
| Dosieren | Rühren, Leerlauf |
| Rühren | Messen |
| Messen | Bewerten, Leerlauf |
| Bewerten | Korrigieren, Fertig |
| Korrigieren | Dosieren, Fertig |
| Fertig | Leerlauf |
| Abbruch | Leerlauf (nur durch Quittieren) |

Abbruch ist aus jedem Zustand erreichbar. Pumpen laufen nur in Dosieren, der Rührer nur in Rühren: Jeder Aktorbefehl geht durch `GuardedActuators`, das ausserhalb dieser Zustände `ActuatorNotAllowed` wirft. Die geführten Abläufe (Datenerfassung, Kalibrierung) benutzen dieselben Zustände für ihre Einzelschritte und warten dazwischen in Leerlauf; welcher Ablauf offen ist, sagt `status.mode`.

### Befehle

Jeder Befehl ist eine Methode des `Controller`, aus jedem Thread aufrufbar. Er prüft, ob er im Moment erlaubt ist, und kehrt sofort zurück; die Arbeit macht der Arbeits-Thread, das Ergebnis kommt über den Status. Ein nicht erlaubter oder ungültiger Befehl wirft `CommandError` mit deutschem Text für den Benutzer (Vorschlag für S5: HTTP 409 mit diesem Text). Der Text nennt den Befehl mit seinem deutschen Namen, zum Beispiel «Mischen starten» ist im Zustand Leerlauf nicht möglich (`klex.control.texts.COMMAND_TEXT`, Schlüssel ist der Befehlsname). Die Namen stehen in `klex.control.Command` (Wert = Methodenname), die im Moment erlaubten in `status.allowed_commands`.

**Mischbetrieb (F50)**

| Befehl | erlaubt | Wirkung |
|---|---|---|
| `capture()` | Leerlauf, Auswahl, Rezept; Kamera kalibriert | Erfassen: Bild aufnehmen, dominante Farben bestimmen, dann Auswahl mit `status.candidates`. Leere Fotobox: zurück in Leerlauf mit `status.message`, keine Störung. |
| `select_colour(index)` | Auswahl | Farbe `candidates[index]` wird Zielfarbe, weiter wie `set_target` |
| `set_target(lab, source="lab")` | Leerlauf, Auswahl, Rezept | Direkte Eingabe (F13). `lab` ist ein `Lab`; Hex und RGB wandelt S5 mit `Lab.from_hex` / `Lab.from_srgb8` um und gibt die Herkunft als `source` mit (`"hex"`, `"rgb"`, `"lab"`). Zustand Rezept mit `status.recipe` (Rezept und erwartete Abweichung, F22). |
| `start_mix()` | Rezept, Rezept erreichbar, Sensor kalibriert | Mischvorgang in einen frischen, leeren Becher. Endet in Fertig mit `status.end_reason`. |
| `reset()` | Fertig | Becher entnommen, zurück in Leerlauf |

Ist die Zielfarbe nicht erreichbar (`recipe.reachable == False`), bleibt das Gerät in Rezept, `start_mix` ist nicht erlaubt, `status.message` nennt den Grund, und der abgelehnte Vorgang steht mit `end_reason = unreachable` im Protokoll (T08). Es wurde keine Pumpe gestartet.

Der Mischvorgang: Erstmischung dosieren (eine Pumpe nach der anderen), rühren, beruhigen, messen (Mittel aus `sensor.readings_per_measurement` Einzelmessungen), bewerten, bei Bedarf korrigieren. Nach jeder Messung wird in dieser Reihenfolge geprüft:

| Ergebnis | Bedingung |
|---|---|
| `reached` | Delta E ≤ `mixing.delta_e_limit` |
| `max_rounds` | Durchgang `mixing.max_rounds` ist gemessen |
| `max_volume` | im Becher ist weniger als `mixing.min_dose_ml` Platz bis `mixing.max_volume_ml` |
| `max_time` | `mixing.max_total_time_s` ist erreicht, oder der nächste Durchgang würde laut Schätzung darüber hinaus dauern (er wird dann nicht begonnen) |
| `no_improvement` | der Optimierer meldet `improves == False` |

Eine Zugabe, die den Becher über `max_volume_ml` füllen würde, wird vor dem Dosieren proportional gekürzt. Der Becherinhalt laut Buchführung überschreitet 100 ml nie.

**Abbruch und Quittieren (F05, F61 bis F63)**

| Befehl | erlaubt | Wirkung |
|---|---|---|
| `abort()` | solange ein Ablauf arbeitet (`busy`); in Auswahl und Rezept; im Selbsttest zwischen zwei Zielfarben | Arbeitet ein Ablauf: Aktoren sofort aus, Zustand Abbruch, `end_reason = user_abort`, protokolliert. Wartet das Gerät nur auf den Benutzer: direkt zurück in Leerlauf (es muss nichts gesichert werden), ebenfalls protokolliert. |
| `acknowledge()` | Abbruch, Not-Aus nicht mehr gedrückt | Hardware neu initialisieren (schärft die Aktoren), zurück in Leerlauf. Bleibt eine Komponente gestört, steht sie in `status.hardware_faults`. Der Befehl wartet, bis die Initialisierung versucht wurde (in der Regel Millisekunden). Lässt sich danach ein Aktor nicht in Betrieb nehmen oder nicht abschalten, wird er mit `CommandError` und deutschem Grund abgelehnt und das Gerät bleibt in Abbruch (siehe «Ausgang lässt sich nicht abschalten»). |
| `heartbeat()` | immer | Lebenszeichen des Dashboards, siehe unten |

**Datenerfassung (F51)**

| Befehl | erlaubt | Wirkung |
|---|---|---|
| `start_data_capture(series=None, seed=None, random=False)` | Leerlauf, Sensor kalibriert | Modus `data_capture`, frischer Becher. `series` benennt die Sitzung, jeder Becher bekommt daraus seine Serie (`<series>-b1`, `-b2`, ...). Zugaben ohne Mengenangabe folgen dem Erfassungsplan des Modelltrainings (`collection_plan`, Abschnitt 5), mit `random=True` sind sie zufällig. |
| `add_data_point(additions_ml=None)` | Modus `data_capture`, kein Becherwechsel verlangt | Zugabe dosieren (fünf Mengen in ml, ohne Angabe die nächste des Plans oder eine zufällige), rühren, messen, Datenpunkt mit dem **gesamten** Becherinhalt und den normierten Sensorkanälen speichern (kumulativ). Eine Zugabe, die nicht mehr passt, wird abgelehnt. |
| `measure_cup(extra_stir_s=0.0)` | Modus `data_capture`, Becher nicht leer, kein Becherwechsel verlangt | Misst den Becherinhalt erneut, ohne etwas zuzugeben (T05, T09). Mit `extra_stir_s > 0` wird zuerst so lange gerührt und die Beruhigungszeit abgewartet. Ergebnis in `status.last_measurement` und `status.last_channels`. Es wird **nichts** in die Datenbank geschrieben (kein doppelter Datenpunkt). |
| `confirm_cup_change()` | Modus `data_capture` | neuer leerer Becher, neue Serie |
| `end_session()` | Modus `data_capture` und in jeder Kalibrierung | Sitzung beenden, zurück in Leerlauf |

Sind die Zugaben des Plans für diesen Becher gemacht (im Zufallsbetrieb: passt die nächste Zugabe von `control.data_capture_addition_ml` nicht mehr in den Becher), steht `status.prompt = "cup_change"` und `add_data_point` ist gesperrt, bis der Becherwechsel bestätigt ist. Der Plan füllt die Becher absichtlich verschieden voll und gibt in einzelnen Schritten nur Wasser zu. Nach dem letzten Becher des Plans (zehn) geht es mit einem neuen Plan weiter. `status.data_capture`: `series`, `cup_number`, `points_in_cup`, `points_total`, `room_ml`, `source` (`plan` oder `random`), `steps_left_in_cup` (verbleibende Zugaben des Plans, im Zufallsbetrieb `None`). In der Datenbank trägt jeder Datenpunkt seine Herkunft in `source`: `plan`, `random` oder `manual`.

Zustandsweg von `measure_cup`: ohne Rühren Leerlauf, Messen, Leerlauf. Mit Rühren Leerlauf, Dosieren, Rühren, Messen, Leerlauf; in Dosieren läuft dabei keine Pumpe. F03 kennt keinen Weg von Leerlauf nach Rühren, und es wurde keiner hinzugefügt: Der Rührer läuft weiterhin nur im Zustand Rühren. Abbruch, Not-Aus, Störungen und Lebenszeichen wirken wie in jedem anderen Ablauf.

**Modell (F20, F24)**

| Befehl | erlaubt | Wirkung |
|---|---|---|
| `retrain_model()` | Leerlauf, Modus `none` | Erstellt das Mischmodell neu aus allen gespeicherten Datenpunkten (`refit_model(db, settings, include_runs=False)`, Abschnitt 5), speichert es und nimmt Modell und Optimierer sofort in Betrieb. Läuft im Arbeits-Thread: `busy` und `status.model.training` gelten, solange gerechnet wird, in dieser Zeit ist kein Befehl erlaubt (auch nicht `abort`, es bewegt sich nichts). |

Ergebnis in `status.message`: bei Erfolg `Modell neu erstellt: <Variante>, mittleres Delta E <x> auf den Prüfdaten`, bei zu wenig Datenpunkten ein Hinweis; das ist keine Störung, das Gerät bleibt in Leerlauf. `status.model` (`ModelInfo`) beschreibt das Modell, aus dem die Rezepte kommen: `name` (Variante), `fitted` (`False`: geschätzte Koeffizienten, noch keine Messdaten), `training`, `trained_at` und `comparison` (das `Comparison.to_dict()` des letzten Trainings seit dem Start, sonst `None`).

Jeder gemessene Durchgang eines Mischvorgangs (auch im Selbsttest) wird zusätzlich als Datenpunkt gespeichert, mit Becherinhalt, Messwert und Sensorkanälen: Serie `run-<run_id>`, `source` = `mix` oder `selftest`. So lernt das Modell aus dem normalen Betrieb (Risikotabelle, Kapitel 7.3). Darum liest `retrain_model` nur Datenpunkte und nicht noch einmal die Durchgänge.

**Selbsttest (F52)**

| Befehl | erlaubt | Wirkung |
|---|---|---|
| `start_selftest(targets=None)` | Leerlauf, Sensor kalibriert | Rechnet für jedes Feld der Referenzkarte ein Rezept, nimmt die erreichbaren Felder mit der kleinsten erwarteten Abweichung (Standard `selftest.targets_per_run`), wartet auf den ersten Becher. Kein erreichbares Feld: Leerlauf mit `status.message`. |
| `confirm_cup_change()` | Modus `selftest`, `prompt == "cup_change"` | vollständiger Mischvorgang für die nächste Zielfarbe, endet in Fertig |
| `reset()` | nach der letzten Zielfarbe | zurück in Leerlauf |

Vor jeder Zielfarbe wartet das Gerät auf `confirm_cup_change()`. `status.selftest`: `series`, `patches` (Namen der Zielfelder), `next_index`, `results`, `finished`. Jedes Ergebnis (`SelftestResult`): `patch`, `target`, `run_id`, `end_reason`, `final_delta_e`, `rounds`, `delta_e_per_round`. Die Vorgänge stehen mit `RunMode.SELFTEST`, der gemeinsamen Serie und `target_source = "card:<Feldname>"` in der Datenbank.

**Kalibrierung (F53)**

| Befehl | erlaubt | Wirkung |
|---|---|---|
| `start_pump_calibration(channel)` | Leerlauf | Modus `calibrate_pump` für einen Kanal |
| `run_pump_calibration(seconds=None)` | kein Lauf ohne eingegebene Menge offen | Pumpe läuft feste Zeit. Ohne Angabe abwechselnd `dosing.calibration_run_s` und `dosing.calibration_short_run_s`: Erst zwei verschiedene Laufzeiten trennen Fördermenge und Nachlauf. |
| `enter_pump_amount(measured_ml)` | nach einem Lauf | gemessene Menge; Fördermenge und Nachlauf werden aus allen Läufen neu berechnet |
| `start_camera_calibration()` | Leerlauf, Referenz hat ein Raster | Modus `calibrate_camera` (ein Bild einer Karte mit Raster; für Einzelfelder siehe unten) Ist die geladene Referenz eine Liste einzelner Felder (`card.is_list`), steht der Befehl nicht in `allowed_commands` und wird mit dem Hinweis auf die Kalibrierung mit Einzelfeldern abgelehnt. |
| `capture_camera_calibration()` | Modus `calibrate_camera` | Referenzkarte aufnehmen, Korrektur berechnen. Karte nicht auswertbar: `status.message` nennt den Grund, erneuter Versuch möglich, keine Störung. |
| `start_sensor_calibration()` | Leerlauf | Modus `calibrate_sensor` |
| `measure_sensor_step(patch=None)` | Modus `calibrate_sensor` | misst den anstehenden Schritt: Dunkelwert (LED aus), Weisswert, dann Feld um Feld der Karte. `patch` wählt ein Feld ausser der Reihe oder misst es neu. |
| `save_calibration()` | Ergebnis vorhanden (`status.calibration.can_save`) | speichert mit Datum, die Kalibrierung gilt ab sofort, zurück in Leerlauf |

`status.calibration` (`CalibrationInfo`): `kind` (`pump`, `camera`, `sensor`), `can_save`; Pumpe: `channel`, `runs` (Paare Sekunden und ml), `pending_run_s`, `suggested_run_s`, `flow_ml_per_s`, `afterflow_ml`; Sensor: `next_step` (`dark`, `white`, `patch`), `next_patch`, `next_patch_name`, `next_patch_lab`, `patches_measured`, `patches_total`; Kamera: `residual_delta_e`. Die Sensorkalibrierung braucht Dunkelwert, Weisswert und mindestens drei Felder. Eine gespeicherte Kalibrierung, die die aktuelle Umsetzung nicht lesen kann (anderes `method`), wird beim Start nicht übernommen und im Ereignisprotokoll vermerkt: Der Benutzer kalibriert neu.

**Kamerakalibrierung aus Einzelfeldern (F11, F53)**

Für eine Referenz ohne Raster, zum Beispiel einen Farbfächer: Jedes Feld der Referenzliste wird einzeln in der Fotobox an den Messort gelegt und aufgenommen (Abschnitt 8, «Kalibrierung aus Einzelfeldern»). Der Ablauf steht neben der Kalibrierung mit einem Kartenbild (`start_camera_calibration`); beide bleiben als Befehle verfügbar, und beide ergeben dieselbe Art Kamerakalibrierung. Modus `calibrate_camera_patches`, `status.calibration.kind == "camera_patches"`.

| Befehl | Argumente | erlaubt | Wirkung |
|---|---|---|---|
| `start_patch_calibration()` | keine | Leerlauf | Modus `calibrate_camera_patches`, `prompt = "flat_frame"` |
| `capture_flat_frame()` | keine | im Ablauf jederzeit | Weissbild der leeren Fotobox aufnehmen (liefert den Randabfall). Empfohlen als erster Schritt, später wiederholbar. Danach `flat = "done"`. |
| `skip_flat_frame()` | keine | solange `flat == "pending"` | ohne Weissbild weiter, `flat = "skipped"` |
| `capture_patch(patch=None)` | `patch`: Index in der Referenzliste ab 0, oder nichts | nach dem Schritt Weissbild | Das aufgelegte Farbfeld aufnehmen. Ohne `patch` gilt es als das nächste noch offene Feld (`next_patch`). Mit `patch` ein Feld ausser der Reihe oder ein schon aufgenommenes noch einmal (ersetzt es). |
| `remove_patch(patch)` | `patch`: Index ab 0, Pflicht | mindestens ein Feld aufgenommen | ein aufgenommenes Feld wieder entfernen |
| `finish_patch_calibration()` | keine | `status.calibration.can_finish` | Kalibrierung berechnen, **mit Datum speichern und sofort verwenden**. Der Ablauf bleibt offen und zeigt die Restabweichung pro Feld; Felder lassen sich danach noch wiederholen und der Abschluss erneut auslösen. |
| `end_session()` | keine | im Ablauf jederzeit | Ablauf verlassen, zurück in Leerlauf. Vor dem Abschluss wird nichts gespeichert. |

`save_calibration` gibt es in diesem Ablauf nicht (`can_save` ist immer `False`): Der Abschluss speichert selbst.

Felder von `status.calibration` in diesem Ablauf:

| Feld | Bedeutung |
|---|---|
| `flat` | `"pending"` (noch zu entscheiden), `"done"` (Weissbild liegt vor) oder `"skipped"` |
| `usable`, `needed` | brauchbare Felder bisher und Mindestzahl (7): für die Anzeige «5 von 7» |
| `can_finish` | genug brauchbare Felder für den Abschluss |
| `patches` | alle Felder der Referenzliste (`PatchState`): `index`, `name`, `lab` (Sollwert), `state` (`"open"` noch nicht aufgenommen, `"ok"`, `"saturated"` aufgenommen, aber überbelichtet und nicht mitgerechnet), `delta_e` (Restabweichung nach dem Abschluss, sonst `None`) |
| `next_patch`, `next_patch_name`, `next_patch_lab` | das nächste offene Feld, das der Benutzer auflegen soll; `None`, wenn alle aufgenommen sind |
| `patches_measured`, `patches_total` | Indizes der aufgenommenen Felder (auch überbelichtete) und Länge der Liste |
| `residual_delta_e`, `max_delta_e` | mittlere und grösste Restabweichung nach dem Abschluss, sonst `None` |
| `saved` | der letzte Abschluss ist gespeichert und in Betrieb. Wird wieder `False`, sobald ein Feld oder das Weissbild geändert wird. |

Aufforderungen: `flat_frame` (Fotobox leeren und Weissbild aufnehmen oder überspringen), `place_patch` (Farbfeld `next_patch_name` an den Messort legen und aufnehmen), `None` wenn alle Felder aufgenommen sind.

Meldungen in `status.message`, alle deutsch, keine ist eine Störung, jeder Schritt lässt sich wiederholen:

| Anlass | Beginn der Meldung |
|---|---|
| Weissbild unbrauchbar | `Das Weissbild ist nicht brauchbar: ...` (Box nicht leer oder ungleichmässig beleuchtet, überbelichtet) |
| Farbfeld nicht auswertbar, nichts aufgenommen | `Das Farbfeld ist nicht auswertbar: ...` (bedeckt den Messort nicht, Messort zu klein) |
| Farbfeld überbelichtet, aufgenommen als `saturated` | `Das Farbfeld «Name» ist überbelichtet und zählt nicht. ...` |
| Abschluss nicht möglich | `Die Kalibrierung lässt sich nicht berechnen: ...` (zu wenige brauchbare Felder oder Farben zu ähnlich; Aufnahmen passen nicht zu den Sollwerten) |
| Abschluss gelungen | `Kamerakalibrierung gespeichert: <n> Farbfelder, mittleres Delta E <x>` |

Die Gründe kommen aus `CalibrationError.reason` und `.patch` der Bildverarbeitung (`klex.control.texts.calibration_problem`), auch bei der Kalibrierung mit Karte («Die Referenzkarte ist nicht auswertbar: Farbfeld 3 ...»). Der englische Fehlertext steht im Ereignisprotokoll.

**Welche Kamerakalibrierung das Dashboard zuerst anbietet:** `status.camera_calibration_default`, `"patches"` (Standard) oder `"card"`, aus der Einstellung `control.camera_calibration_default`. Die andere bleibt erreichbar. Ist die geladene Referenz eine Liste einzelner Felder, lautet der Wert unabhängig von der Einstellung `"patches"`, weil nur dieser Ablauf zu einer Liste passt.

**Kamera und Sensor bleiben zwei getrennte Abläufe**, auch wenn beide dieselbe Referenzliste abarbeiten. Die Kamera sieht das Feld in der Fotobox, der Sensor an der Messposition über dem Becher: Ein Feld liegt nie an beiden Orten zugleich. Ein gemeinsamer Durchgang hiesse, jedes Feld zweimal umzulegen und zwei Abläufe mit eigenen Fehlern und eigenem Abschluss zu verschränken. Getrennt arbeitet der Benutzer den Fächer zweimal durch, jedes Mal an einem Ort; die Reihenfolge der Felder ist in beiden Abläufen dieselbe.


### Status

`controller.status()` liefert jederzeit eine unveränderliche Momentaufnahme (`Status`), `status.to_dict()` dieselbe als JSON-fähige Daten (Farben als `{"L", "a", "b", "hex"}`, Zeitpunkte als ISO-Text, zusätzlich `cup_total_ml` und `prompt_text`).

| Feld | Bedeutung |
|---|---|
| `revision` | wächst mit jeder Meldung; eine ältere Meldung als die zuletzt gezeigte wird verworfen |
| `state` | `State`, deutscher Name als Wert |
| `mode` | `Mode`: `none`, `mix`, `data_capture`, `selftest`, `calibrate_pump`, `calibrate_camera`, `calibrate_camera_patches`, `calibrate_sensor` |
| `busy` | ein Ablauf arbeitet gerade |
| `stopping` | ein Halt ist angefordert und wird abgeschlossen |
| `allowed_commands` | Tupel der jetzt erlaubten Befehle. Daraus schaltet das Dashboard seine Schaltflächen (Kapitel 4.2). `status.allows("start_mix")` fragt einen ab. |
| `prompt` | worauf das Gerät wartet (`Prompt`): `cup_change`, `measuring_cup`, `enter_amount`, `place_card`, `flat_frame`, `place_patch`, `sensor_dark`, `sensor_white`, `sensor_patch`. Deutscher Text: `klex.control.PROMPT_TEXT`. |
| `message` | deutscher Hinweis zum letzten Befehl (nicht erreichbar, Fotobox leer, Karte nicht auswertbar, Modell neu erstellt oder nicht), sonst `None`. Immer deutsch: Technische englische Fehlertexte der Bildverarbeitung und des Trainings stehen nur im Ereignisprotokoll (`details["error"]`). |
| `round`, `max_rounds` | Durchgang n von max im Mischvorgang |
| `target`, `target_source` | Zielfarbe und Herkunft (`camera`, `hex`, `card:<Feld>`, ...) |
| `candidates` | dominante Farben nach dem Erfassen (`DominantColour`) |
| `recipe` | `Recipe` der Erstmischung mit `expected_delta_e` und `reachable` |
| `cup_ml` | Becherinhalt laut Buchführung, fünf Werte; `cup_total_ml` die Summe |
| `cup_uncertain` | `True`: Die Buchführung des Bechers gilt nicht mehr, weil sich eine Pumpe nicht sicher abschalten liess. Der Becher ist zu verwerfen. Bleibt bis zum erfolgreichen Quittieren. |
| `last_measurement`, `last_delta_e` | letzte Messung und ihr Delta E zur Zielfarbe |
| `last_channels` | dieselbe Messung als zehn normierte Sensorwerte (wie `DataPoint.channels`), sonst `None` |
| `history` | Durchgänge des laufenden Vorgangs (`RoundInfo`: `number`, `dosed_ml`, `cup_ml`, `measured`, `delta_e`, `outcome`, `duration_s`). Für das Delta E pro Durchgang und das Soll-Ist-Farbfeld. |
| `run_id` | Vorgang in der Datenbank |
| `end_reason`, `reason_text` | Grund für Fertig oder Abbruch (`EndReason`) und derselbe als deutscher Text, bei einer Störung mit der Komponente. Texte der Endgründe: `klex.control.END_REASON_TEXT`. Solange ein Aktor sich nicht sicher abschalten lässt, steht hier stattdessen `alarm_text`, damit die Handlungsanweisung überall erscheint, wo der Grund gezeigt wird. |
| `fault` | `FaultInfo` der Störung, die zum Abbruch führte: `source` (Komponente, `dashboard` oder `internal`), `kind` (`missing`, `timeout`, `io`, `connection`, `internal`), `message` (deutsch), `detail` (englisch, technisch) |
| `estop_pressed` | Not-Aus ist im Moment gedrückt |
| `unsafe_actuators` | Aktoren (`pumps`, `stirrer`), bei denen nicht sicher ist, dass sie aus sind; leer im Normalbetrieb |
| `alarm_text` | deutsche Handlungsanweisung dazu («... Sofort Not-Aus drücken und gedrückt lassen, bis der Fehler behoben ist.»), sonst `None`. In jeder Ansicht deutlich zu zeigen. |
| `hardware_faults` | Störungen, die beim Start oder beim letzten Quittieren gefunden wurden |
| `calibrated` | Datum der gültigen Kalibrierung je Art (`pump`, `camera`, `sensor`), `None` wenn keine vorliegt |
| `data_capture`, `selftest`, `calibration` | Angaben zum offenen Ablauf, sonst `None` |
| `model` | `ModelInfo` des Modells in Betrieb: `name`, `fitted`, `training`, `trained_at`, `comparison` |
| `camera_calibration_default` | welche Kamerakalibrierung das Dashboard zuerst anbietet: `patches` oder `card` |

### Meldungen (Q06)

`controller.subscribe(listener) -> unsubscribe`: `listener(status)` wird bei **jeder** Änderung sofort aufgerufen (Zustandswechsel, jede beendete Pumpe, neue Messung, Befehl angenommen, Halt). Es gibt nur diese eine Art Meldung; sie trägt immer den ganzen Status.

- Der Aufruf kommt aus dem Thread, der die Änderung verursacht hat, meist aus dem Arbeits-Thread. Der Listener muss sofort zurückkehren und darf nicht blockieren. Für einen asyncio-Server: `loop.call_soon_threadsafe(queue.put_nowait, status)`.
- Meldungen kommen in der Reihenfolge ihrer `revision`.
- Ein Fehler im Listener wird protokolliert und stört die Steuerung nicht.

`controller.wait_idle(timeout)` wartet, bis kein Ablauf mehr arbeitet, `controller.wait_until(bedingung, timeout)` bis `bedingung(status)` gilt. Beide werfen `TimeoutError`. Sie sind für Tests und Skripte gedacht, nicht für den Webserver.

Das Statusdisplay (F04) führt die Steuerung selbst aus dem Status nach: Zustand, Durchgang n/max, letztes Delta E, bei Fertig und Abbruch der Grund. S5 tut dafür nichts. Ein ausgefallenes Display wird protokolliert und hält nichts an.

### Sicherheit

**Halt.** Benutzerabbruch, Not-Aus und Störung nehmen denselben Weg: `hw.safe_stop()` sofort (aus dem Thread, der den Halt auslöst), der laufende Ablauf endet, die bis dahin dosierte Menge wird aus der tatsächlichen Laufzeit der Pumpe nachgebucht, der Vorgang wird in der Datenbank mit Grund abgeschlossen (der angefangene Durchgang mit `outcome`, ohne Messwert, falls noch keiner vorlag), ein Eintrag geht ins Ereignisprotokoll, Zustand Abbruch. Danach sind die Aktoren entschärft, bis `acknowledge()` sie neu initialisiert. Nichts läuft von selbst wieder an.

**Not-Aus (F61, F62).** Wirkt in jedem Zustand, auch im Leerlauf. Der Status behält den eingefrorenen Vorgang (Rezept, Durchgang, Becherinhalt, letzte Messung, `history`), dieselben Angaben stehen in `details` des Ereignisses `emergency_stop`. Solange der Taster gedrückt ist, ist kein Befehl erlaubt (`allowed_commands` leer). Nach dem Entriegeln bleibt das Gerät in Abbruch, erlaubt ist nur `acknowledge`.

**Störungen (F63).** Sensor oder Kamera antworten nicht oder zu spät, ein Pumpenlauf endet unerwartet, die Verbindung zum Dashboard reisst ab, ein unerwarteter Fehler im Ablauf: sicherer Halt wie oben mit `end_reason = fault` und `status.fault`. Vor jedem Ablauf, der dosiert, werden Pumpen, Rührer, Sensor und Not-Aus-Eingang abgefragt; fehlt etwas, endet der Ablauf, bevor eine Pumpe läuft. Eine Komponente, die beim Start oder beim letzten Quittieren fehlte (`status.hardware_faults`), gilt bis zum nächsten Quittieren als gestört, auch wenn sie inzwischen wieder antwortet: Ihr Treiber wurde nie in Betrieb genommen. Ein Ablauf, der sie braucht, endet mit der Störung dieser Komponente (zum Beispiel «Störung Kamera: keine Antwort»); nach dem Beheben quittiert der Benutzer, und die Komponente wird initialisiert.

**Ausgang lässt sich nicht abschalten (F60, F63).** Der schlimmste Fall: Eine Pumpe oder der Rührer läuft weiter, obwohl die Software abgeschaltet hat (toter Bus, klemmender Schalter). Dann hilft nur der Not-Aus, weil er die Versorgung trennt.

- **Erkennung.** Nur eine Störung der Art `stuck` (Abschnitt 2) bedeutet «nicht sicher aus»: aus einem Pumpenlauf, dessen Abschalten scheitert, vom Ausschalten des Rührers, von `hw.check()` nach jedem Halt (weil `safe_stop()` nie wirft, auch wenn es nicht abschalten konnte) oder von `hw.initialise()` beim Start und beim Quittieren. Fehlt eine Pumpe oder der Rührer nur oder antwortet fehlerhaft (`missing`, `timeout`, `io`), ist der Aktor aus: gewöhnliche Störung, sicherer Halt und Abbruch, keine Aufforderung zum Not-Aus, der Becherinhalt bleibt gültig. Der englische Meldungstext wird nicht ausgewertet. Die deutsche Kurzform von `stuck` ist «lässt sich nicht abschalten» (zum Beispiel «Störung Pumpen: lässt sich nicht abschalten»).
- **Anzeige.** `status.unsafe_actuators` nennt die Aktoren, `status.alarm_text` die Anweisung. Dieselbe Anweisung steht in `status.reason_text`, auf dem Statusdisplay (anstelle des Grunds) und einmal als Ereignis `fault` im Protokoll (`details`: `unsafe_actuators`, `cup_uncertain`). Texte: «Die Pumpen lassen sich nicht sicher abschalten. Sofort Not-Aus drücken und gedrückt lassen, bis der Fehler behoben ist.» und «Der Rührer lässt sich nicht sicher abschalten. Sofort Not-Aus drücken und gedrückt lassen, bis der Fehler behoben ist.» Sind die Pumpen betroffen, folgt «Der Becherinhalt ist unbekannt: Becher verwerfen.»
- **Zustand.** Das Gerät geht in Abbruch, auch wenn die Störung schon beim Start besteht, und bleibt dort. Erlaubt ist nur `acknowledge`, und das wird abgelehnt, solange ein Aktor sich nicht initialisieren lässt oder `hw.check()` ihn noch meldet: «Quittieren ist noch nicht möglich. Die Pumpen lassen sich nicht sicher abschalten. Sofort Not-Aus drücken ...». Erst wenn der Ausgang wieder frei ist und ein neues Quittieren gelingt, wechselt das Gerät in Leerlauf; dabei werden die Ausgänge abgeschaltet und `unsafe_actuators`, `alarm_text` und `cup_uncertain` gelöscht. Wird der Not-Aus zu früh entriegelt, läuft der Aktor wieder an; die Anweisung bleibt deshalb bis zum gelungenen Quittieren stehen.
- **Gewöhnliche Störung eines Aktors.** Auch eine Pumpe oder ein Rührer, die sich beim Start oder beim Quittieren nicht in Betrieb nehmen lassen, ohne `stuck` zu sein, halten das Gerät in Abbruch. Quittieren wird dann abgelehnt mit «Quittieren ist noch nicht möglich: Störung Pumpen: keine Antwort.» (Komponente und Art je nach Störung), bis sie wieder antworten. Fehlende Kamera oder fehlender Sensor verhalten sich wie bisher: Quittieren gelingt, die Störung steht in `hardware_faults`, ein Ablauf, der die Komponente braucht, endet vor dem ersten Pumpenlauf.
- **Buchführung.** Was eine Pumpe nach einem gescheiterten Abschalten fördert, ist unbekannt. `status.cup_uncertain` ist dann `True`, ebenso `cup_uncertain` in den `details` des Ereignisses zum Halt. Die gebuchten Mengen (`cup_ml`, der gespeicherte Durchgang) sind die bis zum Abschaltbefehl und gelten nur noch als Untergrenze.

**Fehler in der Fehlerbehandlung.** Jeder Auftrag des Arbeits-Threads läuft in einer äussersten Behandlung. Scheitert die Behandlung eines Halts selbst (zum Beispiel beim Benennen der Störung, beim Protokollieren oder beim Abschliessen des Vorgangs), folgt ein letzter Halt nur aus Schritten, die nicht scheitern können: `hw.safe_stop()`, Prüfung auf `stuck`, Zustand Abbruch mit Endgrund `fault` und «Interner Fehler der Steuerung», Vorgang abgeschlossen, Ereignis mit dem technischen Fehler in `details["error"]`. Der Arbeits-Thread läuft danach weiter, Quittieren ist möglich. Der Wächter für das Lebenszeichen protokolliert einen eigenen Fehler und prüft weiter. Unbekannte Komponenten oder Störungsarten bekommen einen deutschen Ersatztext («Störung unbekannte Komponente: unbekannter Fehler»), statt den Halt abzubrechen.

**Verbindung zum Dashboard.** S5 ruft `controller.heartbeat()` regelmässig auf, solange mindestens ein Dashboard verbunden ist (Vorschlag: jede Sekunde, ausgelöst durch die Lebenszeichen des Browsers). Jeder Befehl zählt ebenfalls als Lebenszeichen. Bleibt es länger als `control.heartbeat_timeout_s` (5 s) aus, **während ein Ablauf arbeitet** (`busy`), ist das die Störung «Verbindung zum Dashboard verloren». Ohne arbeitenden Ablauf hat ein stilles Dashboard keine Folgen. `heartbeat_timeout_s = 0` schaltet die Überwachung ab (Tests, Vorführung).

### Threads

| Thread | Aufgabe |
|---|---|
| Arbeits-Thread (`klex-control`) | führt alle Abläufe aus und ist der einzige, der Aktoren einschaltet. Schliesst jeden Halt ab (Buchführung, Datenbank, Zustand). |
| Wächter (`klex-watch`) | prüft alle `control.watchdog_interval_s` das Lebenszeichen und löst den Halt aus. Er kann einen laufenden Pumpenlauf beenden. |
| aufrufende Threads (Webserver) | Befehle, `status()`, `heartbeat()`. Alle Methoden des `Controller` sind thread-sicher und blockieren nicht auf Hardware. Ausnahme: `startup()` und `shutdown()`, einmal aus dem Haupt-Thread. |
| Not-Aus-Meldung (Treiber) | fordert nur den Halt an und kehrt sofort zurück |

Befehle arbeiten nie parallel: Solange `busy` gilt, ist nur `abort` erlaubt. Nach einem Befehl kommt die erste Meldung noch aus dem aufrufenden Thread (`busy = True`), alle weiteren aus dem Arbeits-Thread.

### Einstellungen der Steuerung

Gruppe `control` (keine Werte aus dem Pflichtenheft):

| Wert | Standard | Bedeutung |
|---|---|---|
| `control.heartbeat_timeout_s` | 5 s | längste Pause zwischen zwei Lebenszeichen während eines Ablaufs (F63); 0 schaltet ab |
| `control.watchdog_interval_s` | 0.2 s | Takt des Wächters, in echter Zeit |
| `control.poll_interval_s` | 0.5 s | längstes Warten eines Ablaufs ohne Blick auf Halt und Lebenszeichen |
| `control.measure_time_estimate_s` | 1 s | angenommene Dauer einer Messung bei der Prüfung gegen die Gesamtzeit (F44) |
| `control.data_capture_first_ml` | 30 ml | erste zufällige Mischung in einem leeren Becher (F51) |
| `control.data_capture_addition_ml` | 12 ml | jede weitere zufällige Zugabe (F51) |
| `control.camera_calibration_default` | `patches` | Kamerakalibrierung, die das Dashboard zuerst anbietet: `patches` (Einzelfelder) oder `card` (Kartenbild). Ein anderer Wert ist ein Konfigurationsfehler. |
| `dosing.calibration_short_run_s` | 5 s | kurzer Lauf der Pumpenkalibrierung (F53) |

## 13. Webserver und Dashboard (`klex.api`)

Besitzer: S5. Stand: Session S5. Der Webserver enthält keine Gerätelogik: Er reicht Befehle an den `Controller` weiter (Abschnitt 12), liest die Datenbank (Abschnitt 10) und liefert das Dashboard aus.

### Starten

```bash
uv run python -m klex.api                      # auf dem Pi: echtes Gerät (systemd-Dienst, Q04)
KLEX_HW=sim uv run python -m klex.api --demo   # Vorführung am Rechner, dann http://localhost:8000
```

| Angabe | Bedeutung |
|---|---|
| `--host`, `--port` | Adresse und Port. Ohne Angabe gelten `KLEX_HOST` und `KLEX_PORT`, danach `api.host` (`0.0.0.0`) und `api.port` (`8000`). |
| `--demo` | nur Simulator: Sind noch keine Kalibrierungen gespeichert, werden Pumpen, Sensor und Kamera an einem Zwilling des simulierten Geräts kalibriert und gespeichert, damit sofort gemischt werden kann. Mit `KLEX_HW=real` wird die Option abgelehnt. |
| `KLEX_HW`, `KLEX_DATA_DIR`, `KLEX_CONFIG` | wie in den Abschnitten 1 und 2 |
| `KLEX_SIM_SPEED` | Simulator: Faktor auf die Echtzeit. Ohne Angabe gilt `api.sim_default_speed` (8): eine Erstmischung dauert dann rund acht Sekunden. |

Ablauf beim Start: Einstellungen laden, Gerät nach `KLEX_HW` erzeugen, Datenbank öffnen, **einen** `Controller` bauen und starten (Zustand Leerlauf, F06), dann den Server. Beim Beenden (auch mit Strg+C oder nach einem Absturz des Servers) ruft der Start `controller.shutdown()` auf: Aktoren aus.

**Simulator und Lebenszeichen.** `control.heartbeat_timeout_s` wird auf der Geräteuhr gemessen. Läuft die virtuelle Uhr schneller als die Echtzeit, wird das Fenster mit dem Faktor gestreckt, damit es fünf echte Sekunden bleibt. Bei `KLEX_SIM_SPEED=0` (Zeit springt) ist die Überwachung aus. Am echten Gerät wird nichts verändert.

**Hinter einem Reverse Proxy.** Das Dashboard benutzt nur Adressen ohne Host (`/api/...`, `/assets/...`) und leitet die WebSocket-Adresse aus der Seitenadresse ab (`wss`, wenn die Seite über `https` kommt). Der Proxy muss `/api/ws` als WebSocket durchreichen. Das Dashboard erwartet, an der Wurzel der Domain zu liegen.

### Einstellungen

Gruppe `api` (keine Werte aus dem Pflichtenheft):

| Wert | Standard | Bedeutung |
|---|---|---|
| `api.host`, `api.port` | `0.0.0.0`, 8000 | wo der Server lauscht (F02: eigenes WLAN des Pi) |
| `api.heartbeat_interval_s` | 1 s | Abstand der Lebenszeichen des Dashboards (F63) |
| `api.sim_default_speed` | 8 | Geschwindigkeit des Simulators ohne `KLEX_SIM_SPEED` |
| `api.csv_delimiter` | `;` | Trennzeichen der CSV-Exporte |
| `api.max_page_size` | 500 | längste Liste, die ein Lese-Endpunkt in einer Antwort liefert |

### Befehle

`POST /api/commands/<name>` mit einem JSON-Objekt als Argumente (leer oder weggelassen, wenn der Befehl keine hat). `<name>` ist der Wert aus `klex.control.Command`; für jeden Befehl des `Controller` gibt es genau diese eine Adresse (`klex/api/commands.py`, ein Test prüft die Vollständigkeit).

| Befehl | Argumente |
|---|---|
| `capture`, `start_mix`, `abort`, `acknowledge`, `reset`, `confirm_cup_change`, `end_session`, `retrain_model`, `start_camera_calibration`, `capture_camera_calibration`, `start_sensor_calibration`, `save_calibration` | keine |
| `set_target` | genau eines von `{"hex": "#c8a24a"}`, `{"rgb": [200, 162, 74]}` (ganze Zahlen 0 bis 255), `{"lab": [68.5, 4.2, 49.9]}` (L 0 bis 100, a und b von -128 bis 127). Die Herkunft (`hex`, `rgb`, `lab`) geht als `source` an die Steuerung (F13). |
| `select_colour` | `{"index": 0}` |
| `start_data_capture` | `{"series": "reihe-1", "seed": 3, "random": false}`, alle freiwillig |
| `add_data_point` | `{"additions_ml": [c, m, y, k, w]}` oder leer für die nächste Zugabe des Plans |
| `measure_cup` | `{"extra_stir_s": 10}`, freiwillig |
| `start_selftest` | `{"targets": 3}`, freiwillig |
| `start_pump_calibration` | `{"channel": 0}` |
| `run_pump_calibration` | `{"seconds": 20}`, freiwillig |
| `enter_pump_amount` | `{"measured_ml": 20.6}` |
| `measure_sensor_step` | `{"patch": 5}`, freiwillig |

| Antwort | Bedeutung |
|---|---|
| 200 `{"ok": true, "status": {...}}` | angenommen. Der Befehl kehrt sofort zurück; das Ergebnis kommt über den Status. |
| 409 `{"detail": "<deutscher Text>"}` | von der Steuerung abgelehnt (`CommandError`): im Moment nicht erlaubt oder inhaltlich ungültig. **Es wurde nichts an die Hardware geschickt.** |
| 422 `{"detail": "<deutscher Text>"}` | Argumente fehlen, haben den falschen Typ oder sind unbekannt. Der Befehl erreicht die Steuerung nicht. |
| 404 | diesen Befehl gibt es nicht |

`POST /api/heartbeat`: Lebenszeichen ohne WebSocket (für Skripte).

### Live-Status (Q06)

`WebSocket /api/ws`. Der Server schickt sofort und danach bei **jeder** Meldung der Steuerung eine Nachricht:

```json
{"type": "status", "seq": 17, "clients": 2, "status": { ... }, "sim": { ... }}
```

`status` ist `Status.to_dict()` (Abschnitt 12), `clients` die Zahl der offenen Dashboards, `seq` zählt die Nachrichten, `sim` gibt es nur im Simulator. `GET /api/status` liefert denselben Status einmalig.

- Der Browser schickt alle `api.heartbeat_interval_s` Sekunden `{"type": "heartbeat"}`. Jedes davon wird zu `controller.heartbeat()`. Solange mindestens ein Dashboard offen ist, sieht die Steuerung also ein Lebenszeichen; sind alle geschlossen oder getrennt, bleibt es aus, und ein arbeitender Ablauf hält nach `control.heartbeat_timeout_s` sicher an (F63). Der Takt kommt aus einem Web Worker, damit ihn der Browser in einem Tab im Hintergrund nicht drosselt.
- Mehrere Browser: Alle bekommen jede Änderung, jeder darf Befehle schicken; die Steuerung führt nie zwei gleichzeitig aus (der zweite bekommt 409). Pro Browser wird nur die jeweils neueste Nachricht bereitgehalten: Eine langsame Verbindung überspringt Zwischenstände, statt einen Rückstau aufzubauen, und bremst die anderen nicht.
- Bricht die Verbindung ab, verbindet sich das Dashboard jede Sekunde neu und zeigt bis dahin «Keine Verbindung zum Gerät»; alle Schaltflächen sind gesperrt.

### Lesen

| Adresse | Inhalt |
|---|---|
| `GET /api/info` | was sich im Betrieb nicht ändert: Kanäle, Grenzwerte, Referenzkarte (mit `illuminant`, `observer`, `observer_matches`, `stated_for` und `is_list` aus Abschnitt 4), Texte der Endgründe und Aufforderungen, `simulated`, `heartbeat_interval_s`, Liste der Befehle |
| `GET /api/runs?limit=50&offset=0&series=` | Vorgänge, neueste zuerst, jeder mit `rounds` und `end_reason_text` (F45) |
| `GET /api/runs/<id>` | ein Vorgang mit `rounds` und seinen `events`; 404, wenn es ihn nicht gibt |
| `GET /api/events?limit=100&kind=` | Ereignisprotokoll, neueste zuerst |
| `GET /api/data-points?limit=100&series=` | `total`, `series` (Anzahl Becher) und die neuesten Datenpunkte (F51) |
| `GET /api/calibrations` | je Art (`pump`, `camera`, `sensor`): `active_since`, `active` (Güte: Fördermenge und Nachlauf je Kanal, oder Anzahl Felder und `residual_delta_e`; bei der Kamera `way` = `patches` oder `card`, wenn die Notiz des gespeicherten Eintrags den Weg nennt, sonst fehlt das Feld), `unreadable`, `history`; bei den Pumpen zusätzlich `channel_dates` (Datum je Kanal) |
| `GET /api/model` | Modell in Betrieb, Vergleich der beiden Varianten aus `data/exports/modellvergleich.json` (`report`, sonst `null`), Anzahl Datenpunkte (F24, T06) |

Farben kommen überall als `{"L", "a", "b", "hex"}`, Zeitpunkte als ISO-Text. `limit` wird auf `api.max_page_size` begrenzt.

### CSV-Export (F45, T15)

| Adresse | Inhalt |
|---|---|
| `GET /api/export/runs.csv` | Vorgänge mit ihren Durchgängen: **eine Zeile je Durchgang**, die Spalten des Vorgangs wiederholen sich. Ein Vorgang ohne Durchgang (vor dem Start abgelehnt, F22) hat eine Zeile. Mit `?run_id=<id>` nur ein Vorgang. |
| `GET /api/export/data-points.csv` | Datenpunkte: Becherinhalt je Kanal, Messwert, Herkunft, zehn Sensorkanäle |
| `GET /api/export/events.csv` | Ereignisprotokoll, `Details` als JSON |

Alle drei: älteste zuerst, UTF-8 mit BOM, Trennzeichen `api.csv_delimiter`, Dezimalpunkt, deutsche Spaltentitel mit den Kanalnamen aus `channels.labels`, Dateiname `klex_<inhalt>_<datum>-<zeit>.csv`.

### Dashboard

Quelle: `dashboard/` (React, Vite, TypeScript). Gebaut nach `klex/api/static/` und dort **eingecheckt**, weil der Pi weder Node noch Internet hat. FastAPI liefert die Dateien aus; unbekannte Adressen ausserhalb von `/api` ergeben die Startseite. Die Schrift (Instrument Sans) liegt im Build, es gibt keine Anfrage ins Internet. `/docs` und `/redoc` von FastAPI sind abgeschaltet, weil sie Skripte von einem CDN laden würden; `/openapi.json` bleibt.

```bash
cd dashboard
npm ci
npm run build      # Typprüfung und Build nach klex/api/static
npm run dev        # Entwicklung mit Vite, /api geht an localhost:8000
```

Nach jeder Änderung in `dashboard/` neu bauen und `klex/api/static` mit einchecken. Der CI-Job `dashboard` baut neu und schlägt fehl, wenn der eingecheckte Build nicht dem entspricht, was die Quelle ergibt.

Vier Ansichten (`#/mischen`, `#/betriebsarten`, `#/kalibrierung`, `#/protokoll`). Regeln, die für alle gelten:

- Eine Schaltfläche für einen Befehl ist genau dann aktiv, wenn `status.allowed_commands` ihn nennt und die Verbindung steht. Das Dashboard entscheidet nie selbst, was erlaubt ist.
- Not-Aus, Abbruch, Störungen und Verbindungsverlust stehen in jeder Ansicht zuoberst. «Quittieren» gibt es nur im Zustand Abbruch und nicht, solange der Not-Aus gedrückt ist (F62).
- Hinweise der Steuerung (`status.message`) und abgelehnte Befehle (Text der 409-Antwort) erscheinen als Zeile unter dieser Meldung.

### Simulator-Bedienfeld

Nur wenn das Gerät simuliert ist (`hw.simulated`): `GET /api/sim` und `POST /api/sim/estop`, `/scene`, `/cup`, `/sensor`, `/fault`, `/jam`, `/mishap`, `/assist`. Mit einem nicht simulierten Gerät gibt es diese Adressen nicht (Test `test_no_simulator_routes_on_a_device_that_is_not_simulated`). Im Dashboard ist das Feld gestrichelt umrandet und mit «Simulator, nicht Teil des Geräts» beschriftet.

Das Feld tut, was am echten Gerät eine Person von Hand tut: Not-Aus drücken und entriegeln, Gegenstand oder Referenzkarte in die Fotobox legen, ein Farbfeld unter den Sensor halten, einen leeren Becher einsetzen, eine Komponente ausfallen lassen. Es wirkt nur auf die virtuelle Welt (`hw.world`), nie auf die Hardware-Schnittstellen. Der «Helfer» (Standard: ein) erledigt die Handgriffe, die ein Befehl voraussetzt, unmittelbar bevor der Befehl an die Steuerung geht (frischer Becher vor `start_mix`, Karte vor `capture_camera_calibration`, leere Fotobox vor `capture_flat_frame`, das verlangte Farbfeld am Messort vor `capture_patch`, das verlangte Farbfeld unter dem Sensor vor `measure_sensor_step`). In der Pumpenkalibrierung zeigt das Dashboard, was wirklich im Messbecher ist, damit man den Wert eintragen kann.

**Kamerakalibrierung aus Einzelfeldern im Simulator.** `/scene` kennt neben `object`, `card` und `empty` die Fotobox mit einem einzelnen Streifen des Farbfächers am Messort: `{"kind": "patch", "patch": <Index>}` (ein einfarbiger Gegenstand, der 30 % des Bilds bedeckt, wie in den Tests der Bildverarbeitung) und `{"kind": "overexposed"}` (ein Streifen, heller als die Kamera aufnehmen kann). `/mishap` plant eine Panne für den nächsten Handgriff des Helfers, einmalig: `{"kind": "flat"}` (beim nächsten Weissbild liegt noch der Gegenstand in der Box), `{"kind": "patch"}` (das nächste Farbfeld ist überbelichtet), `{"kind": null}` hebt sie auf. So lassen sich die Hinweise der Steuerung auch mit eingeschaltetem Helfer zeigen. Mit `--demo` stammt die gespeicherte Kamerakalibrierung aus dem Weg, den `control.camera_calibration_default` nennt (Standard: Einzelfelder mit Weissbild).

`/jam` mit `{"component": "pumps" | "stirrer", "jammed": true | false}` ruft `hw.world.jam_output` und `free_output` auf: ein Ausgang, der sich nicht mehr abschalten lässt (Abschnitt 3). Das Feld zeigt nur die Schaltflächen; was das Gerät daraufhin meldet, bestimmt die Steuerung.

### Ansicht Kalibrierung, Kamera

Im Leerlauf stehen beide Wege nebeneinander, der aus `status.camera_calibration_default` zuerst und hervorgehoben: «Mit Farbfächer (Einzelfelder)» (`start_patch_calibration`) und «Mit Referenzkarte» (`start_camera_calibration`). Gibt die Referenz ihre Werte für einen anderen Beobachter an (`observer_matches == False`), steht darunter und im Ablauf eine ruhige Zeile dazu. Eine Referenz ohne Raster (`is_list`) lässt sich im Simulator nicht als Karte einlegen.

Der Ablauf mit Farbfächer (`status.calibration.kind == "camera_patches"`):

- Oben, beim Scrollen der Liste mitlaufend: der anstehende Schritt mit **einer** grossen Schaltfläche. Zuerst das Weissbild (`capture_flat_frame`, daneben `skip_flat_frame`), danach das nächste Feld mit Farbfeld und Namen (`calibration.next_patch_name`, `capture_patch` ohne Argument). Direkt darunter erscheint `status.message` als Hinweis; keine dieser Meldungen wird als Störung gezeigt.
- Kopfzeile: «n von m nötigen Feldern brauchbar» (`usable`, `needed`), aufgenommene Felder, Stand des Weissbilds.
- Liste aller Felder der Referenz: Farbfeld des Sollwerts, Name, Zustand (offen, aufgenommen, überbelichtet), nach dem Abschluss die Restabweichung. Je Feld «Aufnehmen» oder «Wiederholen» (`capture_patch` mit `patch`) und «Entfernen» (`remove_patch`).
- «Kalibrierung berechnen und speichern» (`finish_patch_calibration`), «Weissbild wiederholen», «Beenden» (`end_session`). Nach dem Abschluss bleiben «Gespeichert und in Betrieb», mittlere und grösste Restabweichung stehen, bis der Benutzer den Ablauf verlässt; ändert er danach ein Feld, steht dort «Geändert seit dem letzten Speichern».

## 14. Testprotokoll (`klex.protokoll`)

Gebaut von S7. Führt die Tests aus Kapitel 8 mit Softwareteil durch und schreibt pro Lauf einen Protokolleintrag. Benutzt nur die Befehle des `Controller` (Abschnitt 12), `klex.vision.repeatability` (T04), `klex.color.training` (T06), und für die Tests mit Dashboard die Anwendung und den Export aus `klex.api` (Abschnitt 13). Kein anderes Modul hängt von diesem Paket ab.

```
uv run python -m klex.protokoll liste
uv run python -m klex.protokoll T03 --wer "Name"
uv run python -m klex.protokoll alle [--optik shares|path]
uv run python -m klex.protokoll T12 --schritt sensor   # oder kamera, dashboard, ausgang
uv run python -m klex.protokoll T01            # leeres Formular
uv run python -m klex.protokoll formulare
```

Rückgabewert 0, wenn jeder durchgeführte Test bestanden ist, sonst 1; 2 bei einem unbekannten Test oder Schritt. Ausgabe nach `<Datenordner>/protokoll/` (mit `--ausgabe` an einen anderen Ort): `testprotokoll.md` (Einträge angehängt, zum Übernehmen ins Testprotokoll), `testprotokoll.jsonl` (ein JSON-Objekt je Eintrag), `protokoll.log` (Meldungen der Steuerung).

| Element | Bedeutung |
|---|---|
| `CHECKS` | die Tests mit Softwareteil: T02 bis T09, T11 bis T15, T17. Je `Check(id, title, requirements, run, steps)` |
| `FORMS` | leere Formulare für T01, T10, T16, T18, T19, T20 (`Form.to_markdown()`); alle zusammen stehen in `docs/testformulare.md` |
| `open_bench(settings, person, optics=None, workdir=None)` | Kontextmanager: das Gerät für einen Protokolllauf, gestartet und im Leerlauf (`Bench`) |
| `run_check(bench, check, writer=None) -> Entry` | führt einen Test durch, bringt das Gerät zurück in den Leerlauf, hängt den Eintrag an |
| `Entry` | `test`, `title`, `requirements`, `started_at`, `software` (Git-Commit), `operator`, `device`, `tables` (Messwerte), `facts`, `criteria` (je `text`, `passed`, `limit`, `setting`), `notes`, `result`, `duration_s`; `to_markdown()`, `to_dict()` |
| `Result` | `bestanden`, `nicht bestanden`, `nicht durchgeführt` (Voraussetzung fehlt), `von Hand auszufüllen` (Formular) |
| `Person` | die Person am Gerät: `do` (etwas tun, dann bestätigen), `now` (jetzt etwas tun, ohne Bestätigung), `read` (Zahl ablesen), `see` (Ja-Nein-Frage). `ConsolePerson` fragt auf der Konsole, `SimPerson` lässt den Simulator handeln und antworten |

**T04 in zwei Varianten.** Ist die Referenz eine Liste (`card.is_list`, Farbfächer) oder wurde die gültige Kamerakalibrierung aus Einzelfeldern erstellt (Vermerk `single patches` der gespeicherten Kalibrierung), verlangt T04 `camera.repeat_patches` Felder nacheinander am Messort und wertet jede Aufnahme mit `vision.patch_colour` aus. Sonst bleibt es bei `klex.vision.repeatability` mit einem Bild der Rasterkarte. Beide ergeben denselben `RepeatabilityReport`. Die Vorbereitung des simulierten Geräts kalibriert die Kamera auf dem Weg, den `control.camera_calibration_default` nennt.

**T12, Schritt `ausgang`.** Nur im Simulator: Während des Rührens klemmt der Ausgang des Rührers (`hw.world.jam_output(Component.STIRRER)`). Geprüft wird, was Abschnitt 12 unter «Ausgang lässt sich nicht abschalten» verspricht: eine Störung der Art `stuck`, Abbruch mit der Aufforderung zum Not-Aus in `status.alarm_text`, `reason_text` und auf dem Display, Quittieren abgelehnt, der Not-Aus hält den Rührer an, nach dem Freigeben gelingt das Quittieren. Am Gerät trägt der Schritt nur eine Bemerkung ein, weil sich ein echter Ausgang ohne Eingriff in die Verkabelung nicht festsetzen lässt.

**Echtes Gerät.** Aufruf am Pi mit `.venv/bin/python -m klex.protokoll ...` (nicht `uv run`). Das Programm benutzt die Datenbank und die Kalibrierungen des Geräts. Der Dienst `klex` muss angehalten sein. Fehlt eine Kalibrierung oder das Modell, wird der Test als «nicht durchgeführt» eingetragen. Datenpunkte, die ein Test erzeugt (T05, T09, T15, T17 über die Datenerfassung, T07, T08, T11, T12, T14 als Durchgänge), bleiben in der Datenbank; ihre Serie beginnt mit der Test-ID oder `run-`.

**Simulator.** Jeder Aufruf baut ein frisches simuliertes Gerät in einem temporären Ordner, kalibriert es über die geführten Abläufe, erfasst 50 Datenpunkte nach dem Erfassungsplan und erstellt das Modell (`klex.protokoll.prepare`). Die Datenbank eines echten Geräts wird nie berührt. `--optik` oder `KLEX_SIM_OPTICS` wählt die Optik des Bechers.

**Tests mit Dashboard (T13, Schritt `dashboard` von T12).** `klex.protokoll.web.Dashboard` startet die Anwendung aus `klex.api.app` auf dem `Controller` des Prüfstands: am Gerät auf `api.host` und `api.port` (der Laptop öffnet `http://10.42.0.1:8000`), im Simulator auf einem freien Port von `127.0.0.1`. `Browser` ist ein Stellvertreter für ein offenes Dashboard: Er hört auf `/api/ws`, schickt die Lebenszeichen und hält fest, wann welche Statusmeldung eintrifft. Dafür startet der Prüfstand das Gerät mit eingeschalteter Überwachung der Lebenszeichen neu (`bench.restart(watched=True, sim_speed=5)`); ein simuliertes Gerät läuft in diesen Tests mit fünffacher Echtzeit statt in virtueller Zeit, weil es eine Verbindung, die einige Sekunden ausbleibt, nur in echter Zeit gibt. In allen anderen Tests ist die Überwachung aus: Das Programm ist kein Dashboard.

Ein Test bekommt das Gerät im Leerlauf und muss es dort hinterlassen. Er darf die Steuerung mit anderen Einstellungen neu starten (`bench.restart(overrides)`), zum Beispiel T08 mit einem Grenzwert, den keine Mischung erfüllt. Der Grenzwert jedes Kriteriums wird aus den Einstellungen gelesen und mit seinem Namen in den Eintrag geschrieben.

Einstellungen (Gruppe `protokoll`, eigene Annahmen ausser den Anzahlen aus dem Testplan):

| Wert | Standard | Bedeutung |
|---|---|---|
| `pump_check_run_s` | 3 s | T02: Laufzeit jeder einzelnen Pumpe |
| `pump_stop_run_s` / `pump_stop_after_s` | 20 s / 2 s | T02: Lauf, der per Befehl gestoppt wird, und Zeitpunkt des Stopps |
| `dose_repeats` | 5 | T03: Ausgaben je Kanal |
| `sensor_repeats` | 10 | T05: Messungen derselben Mischung |
| `reference_colours` | 5 | T07: Referenzfarben |
| `unreachable_target` | (60, 100, −100) | T08: Farbe ausserhalb des erreichbaren Farbraums (L, a, b) |
| `limit_test_delta_e` | 0.02 | T08: Grenzwert, den keine Mischung erfüllt |
| `status_delay_s` | 1 s | T13, Q06: Frist, in der eine Zustandsänderung im Dashboard ankommt |
| `full_runs` | 3 | T14: vollständige Abläufe |
| `capture_additions` | 5 | T15: kumulative Zugaben |
| `repeat_count` | 3 | T17: Wiederholungen je Rezept |
| `repeat_recipes` | drei Rezepte zu 50 ml | T17 und T09; das erste ist auch die Mischung von T05 |
