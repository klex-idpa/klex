# Schnittstellen kleX

Stand: Session S1. Diese Schnittstellen sind mit dem Merge von `s1-fundament` eingefroren. Wer eine Änderung braucht, meldet sie dem Dirigenten (Session `klex`) und ändert nichts selbst.

Massgebend ist der Code. Dieses Dokument reicht aus, um mit S2, S3, S4, S5 und S6 zu beginnen, ohne den Code von S1 zu lesen.

## 1. Überblick

### Module und Besitz

| Paket | Inhalt | Besitzer |
|---|---|---|
| `klex/config.py` | alle Einstellungen | S1 (jede Session ergänzt nur ihre eigene Gruppe) |
| `klex/hal/interfaces.py`, `factory.py`, `clock.py`, `pump_calibration.py` | Hardware-Schnittstellen | S1, eingefroren |
| `klex/hal/sim/` | simuliertes Gerät | S1 |
| `klex/hal/real/` | echte Treiber | S6 |
| `klex/color/lab.py`, `mix.py`, `reference.py` | Farbmathematik, Volumen, Referenzkarte | S1, eingefroren |
| `klex/color/model.py`, `optimizer.py`, `sensor_calibration.py` | Schnittstellen und Fabrikfunktionen | S1 (Typen), S3 (Fabrikfunktionen, `predict_volumes`, geänderte Bedeutung von `Recipe`) |
| `klex/color/absorption.py`, `neural.py`, `training.py`, `recipe.py`, `spectral.py` | Mischmodelle, Training und Vergleich, Optimierer, Sensorkalibrierung | S3 |
| `klex/vision/api.py` | Schnittstelle Bildverarbeitung | S1 (Typen eingefroren), S2 ersetzt den Rumpf von `create_vision` |
| `klex/vision/placeholder.py` | Platzhalter Bildverarbeitung | S1, wird von S2 abgelöst |
| `klex/control/state.py` | Zustandsnamen, Endgründe | S1, eingefroren |
| `klex/control/` (Rest) | Zustandsautomat, Abläufe | S4 |
| `klex/api/db.py` | Datenbank | S1, eingefroren |
| `klex/api/` (Rest) | Webserver, Dashboard, CSV-Export | S5 |

Abhängigkeiten laufen nur in eine Richtung: `api` nutzt `control`, `control` nutzt `color`, `vision` und `hal`. `klex/hal/interfaces.py` importiert nichts aus den anderen Modulen. Nur `klex/hal/real/` darf Hardware-Bibliotheken importieren.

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

**Einstellungen.** `klex.config.load_settings()` liefert ein unveränderliches `Settings`-Objekt mit den Gruppen `channels`, `mixing`, `dosing`, `stirring`, `sensor`, `camera`, `vision`, `model`, `selftest`, `wiring`, `paths`. Jeder als «vorläufig» markierte Wert des Pflichtenhefts steht dort und nirgends sonst. Für Tests: `Settings()` (Standardwerte) und `settings.with_overrides({"mixing": {"max_rounds": 3}})`.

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
| `vision.min_colours` / `max_colours` | 3 / 5 | F12 |
| `model.train_fraction` | 0.8 | F20 |
| `selftest.targets_per_run` | 3 | F52 |

Pfade (`settings.paths`): `data_dir` (Standard `data/`, über `KLEX_DATA_DIR` änderbar), daraus `database`, `models_dir`, `exports_dir`, `reference_card`, `config_file`.

## 2. Hardware-Abstraktion (`klex.hal`)

Besitzer der Schnittstellen: S1. Simulation: S1. Echte Treiber: S6.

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

`Fault` hat die Felder `component` (`Component`: `pumps`, `stirrer`, `sensor`, `camera`, `display`, `estop`), `kind` (`FaultKind`: `missing` keine Antwort, `timeout` Zeitüberschreitung, `io` fehlerhafte Antwort) und `message` (englischer Text für das Protokoll). `str(fault)` ergibt eine Zeile für Log und Anzeige. Alle Komponenten melden Störungen in dieser einen Form.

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
| `run(channel: int, seconds: float) -> PumpRun` | Lässt eine Pumpe `seconds` lang laufen und kehrt erst zurück, wenn sie steht. |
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

`on()` (wirft `SafetyViolation`, wenn nicht scharf), `off()` (normales Ausschalten, bleibt scharf), `is_on()`, `safe_stop()` (aus und entschärft), `is_armed()`.

### Farbsensor (`ColourSensor`)

| Methode | Bedeutung |
|---|---|
| `set_led(on: bool)` | Eigene Beleuchtung ein oder aus. Aus für den Dunkelwert (F41). |
| `led_is_on() -> bool` | |
| `read() -> SensorReading` | **Eine** Einzelmessung. |

`SensorReading`: `spectral` (acht Werte, Kanäle F1 bis F8 bei 415, 445, 480, 515, 555, 590, 630, 680 nm, siehe `SPECTRAL_WAVELENGTHS_NM`), `clear`, `nir`, `led_on`. `as_array()` ergibt alle zehn Werte in dieser Reihenfolge, `SensorReading.from_array(werte)` die Umkehrung.

Ein Messwert im Sinn von F40 ist der Mittelwert mehrerer Einzelmessungen: `klex.hal.average_readings([sensor.read() for _ in range(n)])` mit `n = settings.sensor.readings_per_measurement`.

### Kamera (`Camera`)

`capture() -> numpy.ndarray`: ein Bild, `uint8`, Form (Höhe, Breite, 3), RGB. Die festen Einstellungen (F10) stehen in `settings.camera` und werden vom Treiber bei `initialise()` gesetzt. Die Auflösung des simulierten Bildes ist kleiner als die echte; kein Code darf eine feste Bildgrösse annehmen.

### Statusdisplay (`StatusDisplay`)

`show(status: DisplayStatus)` ersetzt die Anzeige. `DisplayStatus`: `state` (deutscher Zustandsname, ein `State`-Wert), `round` und `max_rounds` (Durchgang als n/max), `delta_e` (letzte Abweichung), `reason` (Grund bei Abbruch oder Störung, deutsch). Alle ausser `state` dürfen `None` sein (F04).

### Not-Aus (`EmergencyStop`)

| Methode | Bedeutung |
|---|---|
| `is_pressed() -> bool` | Zustand des Meldekontakts. Wirft `HardwareFault`, wenn der Eingang nicht lesbar ist. |
| `subscribe(listener) -> unsubscribe` | `listener(pressed: bool)` wird bei jedem Wechsel aufgerufen, beim Drücken und beim Entriegeln. Der Aufruf kann aus einem fremden Thread kommen und muss schnell zurückkehren. Der Rückgabewert meldet den Listener wieder ab. |

Die Trennung der Versorgung erfolgt in der Hardware (F60). Die Software meldet, protokolliert und verhindert den Wiederanlauf.

### Für S6: echte Treiber

- Ort: `klex/hal/real/`, eine Klasse je Protokoll, Vorschlag `pumps.py`, `stirrer.py`, `sensor.py`, `camera.py`, `display.py`, `estop.py`.
- `create_real_hardware(settings) -> Hardware` in `klex/hal/real/__init__.py` ausfüllen. Uhr: `klex.hal.SystemClock()`.
- Hardware-Bibliotheken nur innerhalb von `klex/hal/real/` importieren. Der Test `test_no_hardware_library_is_loaded_in_simulation` prüft das.
- Pins und Adressen stehen in `settings.wiring` (Platzhalterwerte, von S6 an den Anschlussplan anzupassen).
- Die Regeln 1 bis 3 oben gelten für die echten Treiber genauso. Die Tests in `tests/test_hal_safety.py` zeigen das erwartete Verhalten.
- Weitere Laufzeitbibliotheken kommen in das Extra `hw` in `pyproject.toml`, nach Rückfrage beim Dirigenten.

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

**Zeit.** Standard ist virtuelle Zeit: Sie läuft nur, wenn jemand `hw.clock.sleep` aufruft, und dann sofort. `KLEX_SIM_SPEED=1` (oder `SimConfig(speed=1.0)`) koppelt sie an die Echtzeit, `10` läuft zehnmal schneller. Das ist für das Dashboard gegen den Simulator gedacht.

**Steuerung der Welt in Tests**

| Aufruf | Wirkung |
|---|---|
| `hw.world.press_estop()` / `release_estop()` | Not-Aus drücken und entriegeln |
| `hw.world.inject_fault(Component.SENSOR, FaultKind.MISSING)` | Komponente fällt aus (`MISSING`, `TIMEOUT`, `IO`); `clear_fault(component)` hebt es auf |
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

`klex.hal.sim.bench` enthält Abkürzungen für Tests: `calibrate_pumps(hw)`, `calibrate_sensor(hw, calibrator, card)`, `calibrate_camera(hw, vision, card)`, `dose(hw, calibration, volumes)`, `stir_and_settle(hw)`, `measure(hw)`, `measure_lab(hw, calibrator, calibration)`. Das sind keine Produktabläufe; die baut S4.

Vorführung: `uv run python -m klex.hal.sim.demo`.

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

**Referenzkarte** (`klex.color.reference`): `ReferenceCard(name, rows, columns, patches)` mit `Patch(name, lab)`, Felder zeilenweise von links oben. `load_reference_card(settings)` lädt `data/referenzkarte.json` (Format von `ReferenceCard.to_dict()`), sonst die Nennwerte des ColorChecker Classic (`default_card()`). `card.cell_box(index, breite, höhe)` gibt den Bildausschnitt eines Felds, wenn die Karte das Bild füllt. Kamera und Sensor werden gegen dieselbe Karte kalibriert (F11, F41).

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

Schnittstelle: S1. Umsetzung: S2 (Stand: Session S2).

```python
vision = create_vision(settings)
calibration = vision.calibrate(frame, card)  # F11
colours = vision.dominant_colours(frame, calibration)  # F12
```

| Element | Bedeutung |
|---|---|
| `calibrate(frame, card) -> CameraCalibration` | Korrektur aus einem Bild der Referenzkarte. Wirft `ValueError`, wenn die Karte nicht auswertbar ist (Gründe siehe unten). |
| `to_lab(pixels, calibration) -> ndarray` | Kamera-RGB (`uint8`, Form (..., 3)) nach CIELAB, gleiche Form. Ohne Ausgleich des Randabfalls, weil die Bildpunkte keinen Ort haben. |
| `dominant_colours(frame, calibration) -> list[DominantColour]` | drei bis fünf dominante Farben des Gegenstands, ohne den Boden der Fotobox. Weniger, wenn der Gegenstand nicht so viele verschiedene Farben hat. **Leere Liste, wenn kein Gegenstand in der Box liegt.** |

`DominantColour`: `lab`, `share` (Anteil an den Bildpunkten **des Gegenstands**, 0 bis 1; die Summe ist 1 abzüglich verworfener Kleinstflächen).

`CameraCalibration` ist reine Daten: `method`, `matrix`, `card` (Name der Karte), `n_patches` (ausgewertete Felder), `residual_delta_e` (mittleres Delta E 2000 auf diesen Feldern), `to_dict()` / `from_dict()`. Sie wird mit `CalibrationKind.CAMERA` und Datum gespeichert (F53). Eine Kalibrierung des früheren Platzhalters (`method = "placeholder-linear-xyz"`) wird mit `ValueError` abgelehnt: neu kalibrieren.

Das Objekt aus `create_vision` (`klex.vision.pipeline.KlexVision`) bietet über die eingefrorene Schnittstelle hinaus:

| Element | Bedeutung |
|---|---|
| `calibration_report(frame, card) -> CalibrationReport` | dieselbe Kalibrierung mit Restabweichung pro Farbfeld, für die Anzeige im Dashboard und das Testprotokoll (F11) |
| `compare_forms(frame, card) -> list[FormResult]` | alle Korrekturformen auf demselben Bild, beste zuerst (Grundlage des Entscheids unten) |
| `frame_to_lab(frame, calibration) -> ndarray` | ganzes Bild nach CIELAB, mit Ausgleich des Randabfalls |
| `patch_colours(frame, card, calibration) -> ndarray` | CIELAB jedes Kartenfelds in einem Bild, Form (Felder, 3) |

`CalibrationReport`: `calibration`, `patches` (je Feld `index`, `name`, `nominal`, `measured`, `delta_e`, `holdout_delta_e`; bei einem überbelichteten Feld sind die letzten drei `None`), `gamma`, `falloff`, dazu `mean_delta_e`, `max_delta_e`, `holdout_mean_delta_e`, `holdout_median_delta_e`, `holdout_max_delta_e`.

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

1. **Reihenfolge RGB.** Das Format ist `"BGR888"` (`PIXEL_FORMAT`): picamera2 liefert damit ein Feld in der Reihenfolge R, G, B. `"RGB888"` würde Rot und Blau vertauschen.
2. **Einschwingen.** Nach dem Start die ersten `camera.settle_frames` (8) Bilder verwerfen; die Controls gelten erst nach einigen Bildern.
3. **Kontrolle.** `check_metadata(metadata, settings.camera)` vergleicht die Metadaten eines Bilds (`ExposureTime`, `AnalogueGain`, `ColourGains`, `LensPosition`) mit der Konfiguration (Toleranz `camera.control_tolerance`, 5 %) und gibt die Abweichungen als Liste zurück. Eine nicht leere Liste bei `initialise()` ist eine Störung der Kamera (`FaultKind.IO`).
4. **Adaptive Tonwertkurve.** Die Abstimmungsdatei der Kamera enthält eine vom Bildinhalt abhängige Kontrastanpassung (`rpi.contrast`, `ce_enable`). Sie ist kein Control und muss in der Abstimmungsdatei abgeschaltet werden. Auf dem Pi zu prüfen, ebenso ob alle Controls der Tabelle auf dem Pi 5 angenommen werden.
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

**`ValueError`** («Karte nicht auswertbar») bei: falschem Bildformat; einem Feld mit weniger als `vision.patch_min_pixels` Bildpunkten; einem Feld, das nicht einfarbig ist (Streuung über `vision.patch_max_std`, die Karte liegt nicht am eingestellten Ort); zu wenigen brauchbaren Feldern (überbelichtete Felder ab `vision.saturation_level` werden ausgelassen, nötig sind mindestens 8); einer mittleren Restabweichung über `vision.max_calibration_delta_e` (5.0: falsche Karte, verdrehte Karte, leere Box).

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

### Dominante Farben (F12)

1. Bild auf etwa `vision.analysis_max_pixels` (60000) Bildpunkte verkleinern, Medianfilter (`vision.smoothing_px`) gegen Rauschen, mit Kalibrierung und Randabfall nach CIELAB.
2. **Hintergrund.** Der Gegenstand liegt in der Mitte und ist kleiner als das Bild. Der Bildrand (`vision.border_share`, 4 % der kürzeren Seite) zeigt nur den Boden; sein Median ist die Hintergrundfarbe. Jeder Bildpunkt näher als `vision.background_delta_e` (8.0) an dieser Farbe ist Hintergrund, egal wo er liegt. Einzelne Störpunkte und der Rand des Gegenstands (Mischpunkte) fallen weg. Bleibt weniger als `vision.min_object_share` (0,5 % des Bilds), ist die Box leer: leere Liste.
3. **Gruppieren.** k-means in CIELAB mit `max_colours + vision.extra_clusters` Gruppen (fester Startwert, gleiches Bild ergibt gleiches Ergebnis). Gruppen, die näher als `vision.merge_delta_e` (5.0, gleich dem Grenzwert der Mischung) beieinander liegen, werden zusammengelegt, immer das nächste Paar zuerst. Gruppen unter `vision.min_share` (3 %) fallen weg, höchstens `vision.max_colours` bleiben.
4. **Reihenfolge.** Grösster Anteil zuerst. Farben, deren Anteile sich um weniger als `vision.share_tie` (0.02) unterscheiden, werden nach Helligkeit geordnet (hellere zuerst), damit das Rauschen sie zwischen zwei Aufnahmen nicht vertauscht.

Grenzen: Ein Teil des Gegenstands in der Farbe des Bodens wird nicht erkannt. `vision.min_colours` wird nicht erzwungen: Ein einfarbiger Gegenstand ergibt eine Farbe. Schatten des Gegenstands auf dem Boden kennt der Simulator nicht; ob sie am Gerät als eigene graue Farbe erscheinen, ist dort zu prüfen.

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

So greifen die Schnittstellen in einem Mischvorgang ineinander. Das ist eine Lesehilfe, kein fertiger Ablauf: Zustände, Grenzen und Fehlerbehandlung baut S4.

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
