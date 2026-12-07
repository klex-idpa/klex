# kleX

kleX ist ein Tischgerät, das eine Farbe erfasst und sie aus fünf Flüssigkeiten nachmischt. Eine Kamera in der Fotobox erkennt die Farben eines Gegenstands, fünf Peristaltikpumpen dosieren Cyan, Magenta, Gelb, Schwarz und Wasser in einen Becher, ein Magnetrührer vermischt, ein Spektralsensor misst die Mischung, und die Software korrigiert sie in einer begrenzten Zahl von Durchgängen.

Die Software läuft vollständig lokal in Python auf einem Raspberry Pi 5. kleX ist eine IDPA (BM2 Technik, BSA Aarau). Verbindlich ist das Pflichtenheft kleX v1.1 (im Projektordner des Teams, nicht in diesem Repository).

Dieses Dokument ist die **Softwarebeschreibung** nach Kapitel 9.1 des Pflichtenhefts. Es beschreibt die Software so, wie sie im Repository steht.

| Dokument | Inhalt |
|---|---|
| `README.md` (dieses) | Softwarebeschreibung: Aufbau, Zustandsautomat, Kalibrierung, Mischmodell, Optimierer, Korrekturkreislauf, Datenbank, Schnittstelle zum Dashboard, verwendete Bibliotheken |
| `docs/installation.md` | Installation und Inbetriebnahme auf dem Raspberry Pi |
| `docs/bedienung.md` | Bedienung und Wartung, Softwareteil |
| `docs/kalibrierung.md` | Kalibrierung, Datenerfassung und Modelltraining Schritt für Schritt |
| `docs/abweichungen.md` | Abweichungen vom Pflichtenheft und Stand jeder Anforderung |
| `docs/testformulare.md` | leere Protokollformulare für die Tests ohne Softwareteil |
| `docs/schnittstellen.md` | Schnittstellen zwischen den Modulen, für die Entwicklung |
| `docs/anforderungen.md` | Auszug aller Anforderungen mit ihren IDs |
| `docs/pumpentest.md` | erster Test von Pi, PCA9685 und einer Pumpe |

## 1. Schnellstart am Entwicklungsrechner

Voraussetzung ist [uv](https://docs.astral.sh/uv/). Die Software läuft mit Python 3.12 und 3.13; uv nimmt eine vorhandene dieser Versionen oder lädt eine. Eine bestimmte Version wählt `uv sync --python 3.12`. Das Repository enthält bewusst keine Datei `.python-version`: Sie liesse uv auf dem Pi die Umgebung des Geräts mit der falschen Version neu bauen.

```bash
git clone git@github.com:klex-idpa/klex.git
cd klex
uv sync
uv run pytest                 # alle Tests, gegen das simulierte Gerät
uv run ruff check
```

Bei jedem Push prüft GitHub dasselbe automatisch (`.github/workflows/ci.yml`), in drei Aufgaben:

| Aufgabe | Was sie prüft |
|---|---|
| `test` | ruff und alle Tests, einmal mit Python 3.12 und einmal mit 3.13 |
| `device-env` | baut die Python-Umgebung so, wie der Pi sie bekommt (`deploy/python-env.sh` auf Python 3.13 mit den Systempaketen), zweimal hintereinander, und führt danach die uv-Befehle aus, die jemand am Gerät tippen könnte. Keiner davon darf die Umgebung auf eine andere Python-Version umbauen oder die Systempakete verlieren, sonst fehlt auf dem Pi die Kamera-Bibliothek |
| `dashboard` | baut das Dashboard neu und schlägt fehl, wenn der eingecheckte Build nicht der Quelle entspricht |

Ohne Hardware läuft alles gegen den Simulator:

```bash
KLEX_HW=sim uv run python -m klex.api --demo  # Dashboard gegen den Simulator: http://localhost:8000
uv run python -m klex.control.demo            # Kalibrierung und ein Mischvorgang auf der Konsole
uv run python -m klex.control.demo "#7d6b3a"  # eigene Zielfarbe als Hex
uv run python -m klex.protokoll alle          # alle Tests aus Kapitel 8 mit Softwareteil
```

`--demo` kalibriert das simulierte Gerät beim ersten Start, damit sofort gemischt werden kann. Im Simulator hat das Dashboard unten ein zusätzliches Feld «Simulator, nicht Teil des Geräts»: Dort geschieht, was am echten Gerät von Hand geschieht (Not-Aus drücken, Becher einsetzen, Gegenstand oder Karte in die Fotobox legen, eine Komponente ausfallen lassen).

Auf dem Gerät startet der Dienst dieselbe Software mit `python -m klex.api`; das Dashboard liegt dort unter `http://10.42.0.1` (Port 80, vom Dienst gesetzt). Von Hand gestartet lauscht sie auf Port 8000. Adresse und Port: `--host`, `--port`, sonst `KLEX_HOST`, `KLEX_PORT`, sonst die Einstellungen `api.host` und `api.port`.

Das Dashboard ist eine eigene kleine Anwendung unter `dashboard/` (React, TypeScript, Vite). Der Pi hat weder Node noch Internet, deshalb liegt die gebaute Fassung eingecheckt unter `klex/api/static/` und wird von dort ausgeliefert. Nach einer Änderung in `dashboard/`:

```bash
cd dashboard
npm ci
npm run build      # Typprüfung und Build nach klex/api/static, mit einchecken
```

Die Installation auf dem Raspberry Pi beschreibt `docs/installation.md`. Dort kommen die Hardware-Bibliotheken aus den Systempaketen (`deploy/install.sh`), nicht aus `uv sync`.

## 2. Architektur und Module

Ein Python-Paket `klex` mit den fünf Modulen aus Kapitel 4.2 des Pflichtenhefts und einem sechsten für das Testprotokoll:

| Modul | Inhalt | Wichtige Dateien |
|---|---|---|
| `klex/hal` | Hardware-Abstraktion: eine Schnittstelle je Komponente, dahinter ein echter Treiber und eine Simulation | `interfaces.py`, `factory.py`, `pump_calibration.py`, `real/`, `sim/` |
| `klex/vision` | Bildverarbeitung: feste Aufnahmeeinstellungen, Kamerakalibrierung, dominante Farben, Wiederholbarkeit | `capture.py`, `calibration.py`, `dominant.py`, `repeatability.py` |
| `klex/color` | Farbmathematik, Delta E 2000, Referenzkarte, Sensorkalibrierung, Mischmodell, Training, Optimierer | `lab.py`, `spectral.py`, `absorption.py`, `neural.py`, `training.py`, `recipe.py` |
| `klex/control` | Zustandsautomat, alle Abläufe, Sicherheitslogik, Status | `machine.py`, `core.py`, `mixing.py`, `modes.py`, `calibration.py`, `controller.py` |
| `klex/api` | Datenbank, Webserver, CSV-Export, ausgeliefertes Dashboard | `db.py`, `app.py`, `commands.py`, `live.py`, `export.py`, `server.py`, `sim.py`, `static/` |
| `dashboard/` | Quelle des Dashboards (kein Python) | `src/views/`, `src/parts/`, `src/live.tsx` |
| `klex/protokoll` | Testprotokoll: führt die Tests aus Kapitel 8 durch und schreibt die Einträge | `checks.py`, `forms.py`, `__main__.py` |

`dashboard/` ist kein Python-Paket und gehört zum Modul `api`. Dazu `klex/config.py` (alle Einstellungen), `tools/` (Inbetriebnahme jeder Komponente am Gerät) und `deploy/` (Installation, Dienst, WLAN, Datensicherung).

**Abhängigkeiten.** `api` benutzt `control`, `control` benutzt `color`, `vision` und `hal`. Die Datenbank (`klex/api/db.py`) wird auch von `control` benutzt, das Training in `color` bekommt sie als Argument. Die Schnittstellen der Hardware (`klex/hal/interfaces.py`) hängen von keinem anderen Modul ab.

**Zwei Geräte hinter einer Schnittstelle.** Jede Hardware-Komponente gibt es als echten Treiber (`klex/hal/real`) und als Simulation (`klex/hal/sim`). Die Umgebungsvariable `KLEX_HW` wählt aus: `real` auf dem Pi (dort Standard), `sim` überall sonst. Alles oberhalb der Hardware-Abstraktion läuft unverändert auf beiden. Nur `klex/hal/real` lädt Hardware-Bibliotheken, und erst in dem Moment, in dem eine Komponente in Betrieb genommen wird: Eine fehlende Komponente ist eine Störung dieser Komponente und kein Absturz beim Start.

| Komponente | Baustein | Anschluss | Treiber |
|---|---|---|---|
| Pumpen | fünf DFRobot DFR0523 an einem PCA9685 | I2C, Pulssignal | `real/pumps.py`, `real/pca9685.py` |
| Rührer | Magnetrührer über Relais oder MOSFET | GPIO oder PCA9685-Ausgang | `real/stirrer.py` |
| Farbsensor | AS7341, acht Spektralkanäle, Clear, NIR | I2C | `real/sensor.py` |
| Kamera | Raspberry Pi Camera Module 3 | CSI, picamera2 | `real/camera.py` |
| Statusdisplay | ST7789, 240 x 240 | SPI | `real/display.py`, `real/render.py` |
| Not-Aus | Meldekontakt (Öffner) | GPIO-Eingang | `real/estop.py` |

**Simulator.** Das simulierte Gerät hat einen Becher mit fünf Flüssigkeiten, deren Absorption sich nach Beer-Lambert addiert, Pumpen mit abweichender Fördermenge, Nachlauf und Streuung, einen Rührer (unvermischte Flüssigkeit wird falsch gemessen), einen rauschenden Sensor, eine Kamera mit Farbfehler und Randabschattung und einen Not-Aus, der die Versorgung in der simulierten Welt selbst trennt. Kalibrierung und Korrektur haben also etwas zu tun. Zwei Dinge sind umschaltbar:

| Variable | Bedeutung |
|---|---|
| `KLEX_SIM_OPTICS=shares` (Standard) | die Farbe im Becher hängt nur von den Anteilen ab, Wasser hellt auf |
| `KLEX_SIM_OPTICS=path` | die Farbe hängt von der Menge Farbstoff im Lichtweg ab, Wasser hellt nicht auf |
| `KLEX_SIM_SPEED` nicht gesetzt | virtuelle Zeit: ein Vorgang von zehn Minuten läuft in Millisekunden |
| `KLEX_SIM_SPEED=1` oder `10` | Echtzeit oder zehnfache Geschwindigkeit, für das Dashboard gegen den Simulator |

Welcher Optik der echte Becher folgt, zeigen erst die Mischversuche. Die ganze Software ist deshalb gegen beide geprüft (`KLEX_SIM_OPTICS=path uv run pytest`).

**Einstellungen.** Jeder Wert, den das Pflichtenheft als «vorläufig» markiert, steht in `klex/config.py` und nirgends sonst, ebenso alle eigenen Annahmen, Pins und Adressen. Ohne Codeänderung lassen sie sich in `data/klex.toml` überschreiben (oder in der Datei, die `KLEX_CONFIG` nennt):

```toml
[mixing]
delta_e_limit = 4.0
max_rounds = 5

[stirring]
stir_time_s = 15
```

Ein unbekannter Name in der Datei ist ein Fehler beim Start, damit ein Tippfehler nicht unbemerkt den Standardwert stehen lässt. `KLEX_DATA_DIR` legt den Datenordner fest (Standard `data/`): Datenbank `klex.sqlite3`, Modelle unter `models/`, Berichte unter `exports/`, Testprotokoll unter `protokoll/`, Herstellerwerte der Referenzkarte in `referenzkarte.json`.

Gruppen: `channels`, `mixing`, `dosing`, `stirring`, `sensor`, `camera`, `vision`, `model`, `selftest`, `control`, `api`, `protokoll`, `wiring`, `paths`.

## 3. Zustandsautomat

Die Zustände sind die elf aus F03. Ihre deutschen Namen sind die Werte im Code (`klex.control.State`) und stehen so im Dashboard und auf dem Statusdisplay.

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Leerlauf
    Leerlauf --> Erfassen: Erfassen
    Leerlauf --> Rezept: Zielfarbe eingeben
    Erfassen --> Auswahl: Farben gefunden
    Erfassen --> Leerlauf: Fotobox leer
    Auswahl --> Rezept: Farbe wählen
    Auswahl --> Erfassen: neu erfassen
    Rezept --> Erfassen: neu erfassen
    Rezept --> Dosieren: Start
    Dosieren --> Rühren
    Rühren --> Messen
    Messen --> Bewerten
    Bewerten --> Korrigieren: über dem Grenzwert
    Bewerten --> Fertig: erreicht oder Grenze
    Korrigieren --> Dosieren: Zugabe
    Korrigieren --> Fertig: keine Verbesserung, Zeit
    Fertig --> Leerlauf: Becher entnommen
    Abbruch --> Leerlauf: Quittieren
    note right of Abbruch
        aus jedem Zustand durch Not-Aus,
        Störung oder Abbruch im Dashboard
    end note
```

Nicht im Bild, um es lesbar zu halten: Aus Auswahl und Rezept führt «Abbrechen» direkt zurück in den Leerlauf (es läuft noch nichts, es muss nichts gesichert werden). Die geführten Abläufe (Datenerfassung, Kalibrierung) benutzen dieselben Zustände für ihre Einzelschritte und warten dazwischen im Leerlauf, deshalb gibt es auch die Wege Leerlauf nach Dosieren, Leerlauf nach Messen, Dosieren nach Leerlauf und Messen nach Leerlauf. Die vollständige Tabelle ist `klex.control.TRANSITIONS` in `klex/control/machine.py`. Jeder andere Wechsel wirft einen Fehler.

**Aktoren nur in ihren Zuständen (F03, F06).** Die Steuerung erreicht Pumpen und Rührer nur durch eine Sperre (`GuardedActuators`): Eine Pumpe läuft nur im Zustand Dosieren, der Rührer wird nur im Zustand Rühren eingeschaltet. Ausschalten ist immer erlaubt. Darunter setzt die Hardware-Abstraktion drei eigene Regeln durch, die auch ein Fehler in der Steuerung nicht umgehen kann:

1. Kein Signal vor der Initialisierung. Pumpen und Rührer verweigern jeden Einschaltbefehl, solange sie nicht «scharf» sind (F06).
2. Nur eine Pumpe. Ein zweiter Pumpenbefehl während eines Laufs wird abgelehnt, und es gibt keinen Befehl für zwei Pumpen (F30).
3. Kein Wiederanlauf. Nach einem sicheren Halt bleiben die Aktoren entschärft, bis der Benutzer quittiert (F62).

**Betriebsarten.** Was das Gerät gerade tut, steht neben dem Zustand in `status.mode`: `none`, `mix` (Mischbetrieb, F50), `data_capture` (Datenerfassung, F51), `selftest` (F52), `calibrate_pump`, `calibrate_camera`, `calibrate_sensor` (F53).

**Befehle.** Jeder Befehl des Dashboards ist eine Methode des `Controller` (`klex/control/controller.py`). Er prüft, ob er im Moment erlaubt ist, und kehrt sofort zurück. Die Arbeit macht ein einziger Arbeits-Thread; nur er schaltet Aktoren ein. Welche Befehle gerade erlaubt sind, steht im Status (`allowed_commands`). Daraus schaltet das Dashboard seine Schaltflächen: Start nur mit erreichbarem Rezept, Abbruch nur während eines Vorgangs, Quittieren nur im Zustand Abbruch.

## 4. Kalibrierverfahren

Drei Kalibrierungen, alle als geführter Ablauf (F53). Jede wird mit Datum in der Datenbank gespeichert; die neueste gilt, ältere bleiben erhalten. Die Schritte am Gerät stehen in `docs/kalibrierung.md`.

### 4.1 Pumpen (F31)

Die Pumpe kennt nur Laufzeiten. Pro Kanal gilt das Modell

```
Menge [ml] = Fördermenge [ml/s] × Laufzeit [s] + Nachlauf [ml]
```

Der Nachlauf ist, was nach dem Stopp noch austritt. Die gewählte Pumpe läuft eine feste Zeit in einen Messbecher, der Benutzer gibt die gemessene Menge ein. Lange und kurze Läufe wechseln sich ab (20 s und 5 s), weil erst zwei verschiedene Laufzeiten Fördermenge und Nachlauf trennen: Durch die Punkte (Laufzeit, Menge) wird eine Ausgleichsgerade gelegt, ihre Steigung ist die Fördermenge, ihr Achsenabschnitt der Nachlauf (`PumpCalibration.fit_runs`). Beim Dosieren rechnet die Steuerung zurück: Laufzeit = (Menge − Nachlauf) / Fördermenge. Nach jedem Lauf bucht sie die Menge aus der **tatsächlichen** Laufzeit in den Becherinhalt, auch wenn der Lauf durch einen Halt verkürzt wurde. So kennt die Software die Zusammensetzung im Becher jederzeit (F31, F61).

### 4.2 Kamera (F10, F11)

Die Kamera arbeitet ohne Automatik: Belichtung, Verstärkung, Weissabgleich und Fokus sind fest (`settings.camera`), `klex/vision/capture.py` macht daraus die Einstellungen für picamera2, und der Treiber prüft bei jedem Start, dass die Kamera sie hält.

Kalibriert wird gegen eine Referenz mit bekannten CIELAB-Werten. Es gibt zwei geführte Wege, die dieselbe Art Kalibrierung ergeben:

- **Einzelne Farbfelder** (Standard, für den RAL-Farbfächer des Teams): zuerst ein Weissbild der leeren Fotobox, dann jedes Farbfeld einzeln an einem festen Messort (`vision.patch_region`), ein Bild pro Feld. Mindestens 7 brauchbare Felder, empfohlen 20 bis 24. Der Abschluss speichert die Kalibrierung.
- **Karte mit Raster**: ein einziges Bild einer Referenzkarte, deren Felder in Zeilen und Spalten liegen (`vision.card_region`).

Welchen Weg das Dashboard zuerst anbietet, legt `control.camera_calibration_default` fest. Die Sollwerte stehen in beiden Fällen in `data/referenzkarte.json` (Format und Vorgehen: `docs/kalibrierung.md`).

Von jedem Farbfeld wird ein gestutzter Mittelwert der Bildpunkte gebildet (der innere Teil des Felds, ohne die hellsten und dunkelsten 10 %). Gesucht ist die Korrektur von Kamerawerten nach CIELAB:

1. Kennlinie: `linear = (Wert / 255) ^ gamma`
2. Randabfall: `linear / (1 − fx·u² − fy·v²)`, u und v laufen über das Bild von −1 bis 1
3. Matrix 3×3 von linearem RGB nach XYZ, danach Umrechnung nach CIELAB

Mit der Karte werden die neun Matrixwerte, `gamma`, `fx` und `fy` gemeinsam nach der Methode der kleinsten Quadrate bestimmt (`scipy.optimize.least_squares`), mit dem Fehler in CIELAB gemessen. Mit einzelnen Feldern liegen alle Felder am selben Ort; der Randabfall (`fx`, `fy`) lässt sich aus ihnen nicht bestimmen und kommt deshalb aus dem Weissbild: Das Bild des leeren Bodens wird in 12 × 8 Blöcke geteilt, und der Abfall der Helligkeit zum Rand wird daran angepasst. Ohne Weissbild gilt `fx = fy = 0`, die Farben stimmen dann nur am Messort. Eine Kalibrierung mit einer mittleren Restabweichung über Delta E 5 wird abgelehnt (falsche Karte, falsche Lage, leere Box). Verglichen wurden vier Formen der Korrektur; die Matrix mit Randabfall war auf zurückgehaltenen Feldern am besten (Tabelle in `docs/schnittstellen.md`, Kapitel 8). Der Vergleich ist im Simulator gemacht und am Gerät zu wiederholen.

**Dominante Farben (F12).** Bild verkleinern und glätten, mit der Kalibrierung nach CIELAB umrechnen, den Boden der Fotobox als Hintergrund entfernen (seine Farbe ist der Median des Bildrands), die übrigen Bildpunkte mit k-means in CIELAB gruppieren, ähnliche Gruppen (näher als Delta E 5) zusammenlegen, kleine Gruppen verwerfen. Ergebnis sind höchstens fünf Farben, die grösste zuerst. Ein einfarbiger Gegenstand ergibt eine Farbe; eine leere Box ergibt keine und führt zurück in den Leerlauf.

### 4.3 Farbsensor (F40, F41)

Ein Messwert ist immer der Mittelwert mehrerer Einzelmessungen (`sensor.readings_per_measurement`, vorläufig 10). Die Kalibrierung hat drei Teile:

1. **Dunkelwert**: Beleuchtung des Sensors aus.
2. **Weisswert**: Beleuchtung ein, weisser Untergrund (leerer Becher) an der Messposition.
3. **Farbfelder** der Referenzkarte an der Messposition, mindestens drei, besser alle.

Jeder Rohwert wird zuerst normiert: `(roh − dunkel) / (weiss − dunkel)`, also 0 für dunkel und 1 für weiss. Die acht normierten Spektralkanäle gehen durch eine Matrix 3×8 nach XYZ und von dort nach CIELAB. Die Matrix entsteht in zwei Stufen der Ausgleichsrechnung gegen die Herstellerwerte der Karte: zuerst kleinste Quadrate in XYZ, dann eine Verfeinerung, die den Fehler in CIELAB minimiert (ein XYZ-Fehler gewichtet helle Felder zu stark). Beide Stufen ziehen die Matrix leicht zu der eines idealen Sensors (`sensor.calibration_ridge`), damit sie auch mit wenigen Feldern bestimmt ist und das Rauschen nicht verstärkt.

Kamera und Sensor werden gegen **dieselbe** Referenz kalibriert (derselbe Farbfächer, zuerst in der Fotobox, dann an der Messposition des Sensors) und liefern damit Farben auf derselben Skala. Die Software rechnet mit dem Weisspunkt D65 und dem 2-Grad-Normalbeobachter; die Werte eines RAL-Fächers gelten in der Regel für den 10-Grad-Beobachter, was `docs/abweichungen.md` (A41) einordnet. Messgeometrie ist Teil der Kalibrierung: Nach jedem Umbau an Kamera, Beleuchtung oder Sensor wird neu kalibriert (Q02), und alte Datenpunkte und das Mischmodell sind dann nicht mehr gültig.

## 5. Mischmodell (F20, F24)

Das Modell beantwortet eine Frage: Welche Farbe hat der Becherinhalt? Es wird aus Datenpunkten erstellt, die das Gerät selbst gemessen hat (F51), nicht aus Herstellerangaben.

### 5.1 Eingabe: Becherinhalt in ml

Das Pflichtenheft schreibt das Modell als Funktion der Anteile: Lab = f(x₁, …, x₅) mit xᵢ ≥ 0 und Σxᵢ = 1. Umgesetzt ist

```
Lab = f(V₁, …, V₅)        Vᵢ ≥ 0, Volumen der fünf Flüssigkeiten im Becher in ml
```

Der Grund: Der Sensor blickt von oben durch die Flüssigkeit auf den weissen Becherboden. Ob die gemessene Farbe nur von den Anteilen abhängt oder von der Menge Farbstoff im Lichtweg (dann macht Wasser den Becher tiefer, aber nicht heller), ist vor den Mischversuchen nicht bekannt. Mit den Volumen als Eingabe kann das Modell beides darstellen; die Anteile lassen sich aus den Volumen immer berechnen, umgekehrt nicht. Die Form des Pflichtenhefts ist als Sonderfall enthalten (`model.predict(anteile)` antwortet für einen Becher mit 50 ml).

### 5.2 Lineares Absorptionsmodell (Hauptvariante)

`klex/color/absorption.py`. Jede Flüssigkeit schluckt in jedem der acht Spektralkanäle einen Teil des Lichts. Absorbanzen addieren sich, also ist die Absorbanz der Mischung in Kanal k eine lineare Funktion des Becherinhalts:

```
A_k = Σᵢ  s_ik · xᵢ  +  Σᵢ  p_ik · Vᵢ / 100 ml          xᵢ = Vᵢ / ΣV   (Anteil)
T_k = 10^(−A_k)                                          vorhergesagter normierter Kanalwert
Lab = CIELAB( M · T )                                    M: Matrix 3×8 der Sensorkalibrierung
```

Die Koeffizienten `s` (Verhalten nach Anteilen) und `p` (Verhalten nach Menge im Lichtweg) werden je Kanal mit nichtnegativer Ausgleichsrechnung aus den Datenpunkten bestimmt (`scipy.optimize.nnls`): Aus jeder Messung wird A_k = −log₁₀(Kanalwert) gebildet, gewichtet mit dem Kanalwert, weil der Logarithmus das Rauschen dunkler Kanäle vergrössert. Negative Absorbanz gibt es nicht; dieses Verbot hält die Anpassung auch mit wenigen Punkten vernünftig.

Welcher der beiden Terme gilt, entscheiden die Daten (`model.behaviour`): `shares` (nur s, Wasser hellt auf), `path` (nur p, Wasser hellt nicht auf) oder `both`. Jeder Kandidat wird fünfmal ohne ein Fünftel der Punkte angepasst und an genau diesen geprüft; `both` gewinnt nur, wenn es deutlich besser ist als der bessere einzelne Term. Sind alle Becher gleich voll, lassen sich die Verhalten nicht unterscheiden; dann gilt `shares`, wie es das Pflichtenheft annimmt. Die Datenerfassung füllt die Becher deshalb absichtlich verschieden voll und gibt in einzelnen Schritten nur Wasser zu.

Bevor ein Modell aus Messdaten vorliegt, rechnet die Software mit geschätzten Koeffizienten (`fitted = False`). Das reicht, um die Abläufe auszuprobieren, nicht für brauchbare Rezepte.

### 5.3 Neuronales Netz (Vergleichsvariante)

`klex/color/neural.py`. Eine verdeckte Schicht mit 12 Neuronen (tanh) vom Becherinhalt direkt auf die drei CIELAB-Werte. Eingaben sind die fünf Anteile und die fünf Mengen (je 100 ml), damit das Netz beide Verhalten lernen kann. Trainiert wird mit `MLPRegressor` von scikit-learn (Verfahren L-BFGS, Gewichtsdämpfung `model.mlp_alpha`); fünf Netze mit verschiedenen Startwerten werden gemittelt, weil ein einzelnes kleines Netz bei so wenigen Datenpunkten zu sehr von seinem Startwert abhängt. Das Pflichtenheft nennt «fünf Anteile auf drei CIELAB-Werte»; die Mengen als zusätzliche Eingaben folgen aus Abschnitt 5.1.

### 5.4 Training, Prüfung und Auswahl (T06)

`klex/color/training.py`, als Befehl `uv run python -m klex.color.training` und im Dashboard.

1. Alle Datenpunkte lesen: die der Datenerfassung und jeden gemessenen Durchgang eines Mischvorgangs (jeder Korrekturdurchgang ist ein bekannter Becherinhalt mit gemessener Farbe).
2. Aufteilen in Training (80 %, `model.train_fraction`) und Prüfung. Ab fünf Bechern kommen alle Punkte eines Bechers in denselben Teil, weil kumulative Punkte eines Bechers einander ähnlich sind und die Prüfung sonst zu leicht wäre.
3. Beide Varianten auf dem Trainingsteil anpassen, auf dem Prüfteil bewerten (mittleres und grösstes Delta E 2000 zwischen Vorhersage und Messung).
4. Die Variante mit dem kleineren mittleren Delta E auf den Prüfdaten wird gewählt (F24), mit allen Punkten neu angepasst und als `data/models/mischmodell.json` gespeichert.
5. Der Vergleich wird als `data/exports/modellvergleich.md` und `.json` für das Testprotokoll geschrieben.

Ein Modell ist eine lesbare JSON-Datei (Koeffizienten oder Gewichte als Zahlen) und hängt nicht von der Version von scikit-learn ab, mit der es trainiert wurde.

## 6. Optimierer (F21 bis F23, F43)

`klex/color/recipe.py`. Beide Aufgaben sind dieselbe Suche: Welche Mengen bringen die vorhergesagte Farbe am nächsten an das Ziel, gemessen in Delta E 2000 (CIEDE2000, aus `colour-science`)?

### 6.1 Rezept der Erstmischung

Die Erstmischung wird bewusst auf eine hellere Farbe gerechnet, damit Korrekturen durch Hinzufügen möglich bleiben (F23): Ziel\* = Ziel mit L + 5 (`mixing.lightness_offset`).

```
V* = argmin  ΔE₀₀( f(V), Ziel* )        mit  Vᵢ ≥ 0   und   ΣVᵢ = 50 ml
```

Das entspricht der Formel des Pflichtenhefts (x\* = argmin ΔE₀₀(f(x), Lab\*), Vᵢ = xᵢ · 50 ml), mit den Volumen statt den Anteilen als Unbekannten.

**Erwartete Abweichung und Erreichbarkeit (F22).** Vor dem Start zeigt das Dashboard die erwartete Abweichung. Sie ist das kleinste Delta E zur **echten** Zielfarbe, das das Modell mit irgendeiner Mischung von 50 ml erreicht, also dieselbe Suche noch einmal ohne Aufhellung. Liegt sie über Delta E 10 (`mixing.unreachable_delta_e`), gilt die Farbe als nicht erreichbar: Der Vorgang lässt sich nicht starten, und die Ablehnung steht im Protokoll. Würde man die Abweichung der aufgehellten Erstmischung nehmen, enthielte sie die gewollte Aufhellung und würde erreichbare Farben schlechter aussehen lassen, als sie sind.

### 6.2 Nachdosierung

Bekannt sind der bisherige Becherinhalt V und seine letzte Messung. Gesucht sind Zugaben:

```
ΔV* = argmin  ΔE₀₀( f(V + ΔV) + Lücke, Ziel )  +  2,0 · ΣΔV / 100 ml
      mit  ΔVᵢ ≥ 0   und   Σ(Vᵢ + ΔVᵢ) ≤ 100 ml

Lücke = Messung(V) − f(V)
```

Gegenüber der Formel des Pflichtenhefts gibt es drei Unterschiede, alle mit Grund:

1. **f(V + ΔV)** statt f((V + ΔV) / Σ(V + ΔV)): das Modell bekommt die Volumen (Abschnitt 5.1).
2. **Die Lücke.** Das Modell ist nie exakt. Was es für diesen Becher falsch vorhersagt, sagt es auch für denselben Becher mit etwas mehr darin falsch voraus. Die Differenz zwischen Messung und Vorhersage wird deshalb auf die Vorhersage nach der Zugabe übertragen. So korrigiert der Kreislauf gegen die Messung und nicht gegen das Modell.
3. **Der Volumenterm.** Von zwei gleich guten Zugaben wird die kleinere gewählt, damit Volumen für spätere Durchgänge bleibt. Das Füllen des ganzen Bechers darf höchstens 2,0 Delta E «kosten» (`mixing.volume_penalty_delta_e`).

Verbessert laut Modell keine Zugabe das erwartete Delta E um mindestens 0,2 (`mixing.min_improvement_delta_e`), meldet der Optimierer «keine Verbesserung»: Dann würde nur Entnehmen helfen, und der Vorgang endet (F44).

### 6.3 Numerik

Gelöst wird mit `scipy.optimize.minimize`, Verfahren SLSQP, mit den Nebenbedingungen als Schranken und Summenregel. Das Problem ist nicht konvex. Deshalb werden zuerst 2000 feste Zufallsmischungen bewertet (einzelne Flüssigkeiten, Mischungen weniger Flüssigkeiten, gleichmässige Mischungen, dünne Mischungen mit viel Wasser), die sechs besten und voneinander verschiedenen sind die Startpunkte. Die Zufallsmischungen sind immer dieselben: Dieselbe Frage ergibt dieselbe Antwort.

Eine Pumpe kann sehr kleine Mengen nicht reproduzierbar fördern. Jede Flüssigkeit wird deshalb entweder weggelassen oder mit mindestens 0,2 ml dosiert (`mixing.min_dose_ml`), und Flüssigkeiten, die fast nichts zur Farbe beitragen, lässt der Optimierer weg, weil jeder Pumpenlauf einen eigenen Fehler hat.

## 7. Korrekturkreislauf und seine Grenzen (F42 bis F46)

`klex/control/mixing.py`. Ein Durchgang ist: dosieren (eine Pumpe nach der anderen), rühren (10 s), beruhigen (3 s), messen (Mittel aus 10 Einzelmessungen), bewerten. Durchgang 1 ist die Erstmischung.

Nach jeder Messung wird Delta E 2000 zur Zielfarbe berechnet und in dieser Reihenfolge geprüft:

| Ergebnis | Bedingung | Einstellung |
|---|---|---|
| Zielfarbe erreicht | Delta E ≤ Grenzwert | `mixing.delta_e_limit` (5) |
| maximale Anzahl Durchgänge | Durchgang 6 ist gemessen | `mixing.max_rounds` |
| maximales Volumen | im Becher ist weniger als 0,2 ml Platz bis 100 ml | `mixing.max_volume_ml`, `mixing.min_dose_ml` |
| maximale Gesamtzeit | 600 s sind erreicht | `mixing.max_total_time_s` |
| keine Verbesserung | der Optimierer findet keine Zugabe, die hilft | `mixing.min_improvement_delta_e` |
| maximale Gesamtzeit | der nächste Durchgang würde laut Schätzung über 600 s hinaus dauern; er wird nicht begonnen | |

Sonst wird die Zugabe dosiert, und der nächste Durchgang beginnt. Eine Zugabe, die den Becher über 100 ml füllen würde, wird vor dem Dosieren proportional gekürzt: Der Becherinhalt laut Buchführung überschreitet 100 ml nie (F32). Der Vorgang endet immer im Zustand Fertig mit einem Grund, der im Dashboard, auf dem Display und in der Datenbank steht.

Jeder gemessene Durchgang wird zusätzlich als Datenpunkt gespeichert (Becherinhalt, Messwert, Sensorkanäle). So lernt das Modell beim nächsten Training aus dem normalen Betrieb (Risikotabelle, Kapitel 7.3 des Pflichtenhefts).

**Sicherer Halt (F05, F61 bis F63).** Abbruch im Dashboard, Not-Aus und Störung nehmen denselben Weg: Pumpen und Rührer sofort aus und entschärft, der laufende Ablauf endet, die bis dahin dosierte Menge wird aus der tatsächlichen Laufzeit nachgebucht, der Vorgang wird mit Grund in der Datenbank abgeschlossen, ein Eintrag geht ins Ereignisprotokoll, Zustand Abbruch. Der eingefrorene Vorgang (Rezept, Durchgang, dosierte Mengen, letzte Messung) bleibt sichtbar. Nichts läuft von selbst wieder an: Erst das Quittieren im Dashboard nimmt die Hardware neu in Betrieb und führt in den Leerlauf, und solange der Not-Aus gedrückt ist, wird auch das abgelehnt.

Als Störung gelten: Sensor oder Kamera antworten nicht, zu spät oder fehlerhaft; ein Pumpenlauf endet unerwartet; der Not-Aus-Eingang ist nicht lesbar; die Verbindung zum Dashboard reisst während eines Ablaufs länger als 5 s ab (`control.heartbeat_timeout_s`); ein unerwarteter Fehler in der Steuerung. Vor jedem Ablauf, der dosiert, werden Pumpen, Rührer, Sensor und Not-Aus-Eingang abgefragt. Fehlt etwas, endet der Ablauf, bevor eine Pumpe läuft.

## 8. Datenbank

SQLite in einer Datei (`data/klex.sqlite3`), Zugriff über `klex/api/db.py`. Zeitpunkte sind ISO-8601-Text in UTC, Volumen in ml, Farben CIELAB (D65). Listen und zusammengesetzte Werte sind JSON-Text. Die Schemaversion steht in `PRAGMA user_version` (aktuell 1); Änderungen werden als neue Migration angehängt, nie in eine bestehende geschrieben.

| Tabelle | Inhalt | Spalten |
|---|---|---|
| `calibrations` | jede Kalibrierung mit Datum (F53) | `id`, `kind` (`pump`, `camera`, `sensor`), `created_at`, `data` (JSON), `note` |
| `data_points` | Datenpunkte für das Mischmodell (F51) | `id`, `created_at`, `series` (Becher), `volumes` (fünf ml-Werte), `lab_l`, `lab_a`, `lab_b`, `channels` (zehn normierte Sensorwerte), `source` (`plan`, `random`, `manual`, `mix`, `selftest`) |
| `runs` | Vorgänge (F45) | `id`, `mode` (`mix`, `selftest`), `series`, `started_at`, `finished_at`, `target_l`, `target_a`, `target_b`, `target_source`, `recipe`, `expected_delta_e`, `end_reason`, `final_delta_e` |
| `rounds` | Durchgänge eines Vorgangs (F45) | `id`, `run_id`, `number`, `created_at`, `dosed` (in diesem Durchgang zugegeben), `cup` (Becherinhalt danach), `measured_l`, `measured_a`, `measured_b`, `delta_e`, `outcome` |
| `events` | Ereignisprotokoll (F05, F61 bis F63) | `id`, `created_at`, `kind` (`emergency_stop`, `fault`, `abort`, `acknowledge`, `info`), `message` (deutsch), `run_id`, `details` (JSON, zum Beispiel der eingefrorene Vorgang) |

`end_reason` und `outcome` sind einer von: `reached`, `max_rounds`, `max_volume`, `max_time`, `no_improvement`, `unreachable`, `user_abort`, `emergency_stop`, `fault`. Ein Vorgang ohne `end_reason` ist einer, den ein Stromausfall unterbrochen hat; beim nächsten Start schliesst ihn die Steuerung als Störung ab.

## 9. Schnittstelle zum Dashboard

Das Dashboard spricht nie mit der Hardware. Es benutzt genau zwei Dinge der Steuerung (`klex.control.Controller`, Vertrag in `docs/schnittstellen.md`, Abschnitt 12):

- **Befehle.** Eine Methode je Schaltfläche, zum Beispiel `set_target`, `capture`, `select_colour`, `start_mix`, `abort`, `acknowledge`, `start_data_capture`, `add_data_point`, `confirm_cup_change`, `start_selftest`, `retrain_model`, die Schritte der drei Kalibrierungen und `save_calibration`. Ein Befehl, der im Moment nicht erlaubt ist, wird mit einem deutschen Text für den Benutzer abgelehnt.
- **Status.** Eine unveränderliche Momentaufnahme mit allem, was das Dashboard zeigt: Zustand, Betriebsart, erlaubte Befehle, worauf das Gerät wartet, Zielfarbe, Kandidaten, Rezept mit erwarteter Abweichung, Becherinhalt, Durchgänge mit Delta E, Grund für Fertig oder Abbruch, Störung, Not-Aus, Datum jeder Kalibrierung, Angaben zum Modell. Bei **jeder** Änderung wird der ganze Status sofort an alle Abonnenten gemeldet (Q06), mit einer laufenden Nummer, damit eine verspätete Meldung verworfen werden kann.

Der Webserver (`klex/api/app.py`, FastAPI) enthält keine Gerätelogik. Er reicht diese beiden Dinge über das Netz weiter, liest die Datenbank und liefert die Dateien des Dashboards aus:

| Adresse | Inhalt |
|---|---|
| `POST /api/commands/<name>` | ein Befehl der Steuerung, Argumente als JSON. 200: angenommen. 409 mit deutschem Text: von der Steuerung abgelehnt, es ging nichts an die Hardware. 422: Argumente ungültig |
| `WebSocket /api/ws` | Live-Status: sofort und bei jeder Änderung der ganze Status als JSON (Q06). In der Gegenrichtung schickt der Browser jede Sekunde ein Lebenszeichen |
| `GET /api/status`, `/api/info` | der Status einmalig; was sich im Betrieb nicht ändert (Kanäle, Grenzwerte, Referenzkarte, Texte) |
| `GET /api/runs`, `/api/runs/<id>`, `/api/events`, `/api/data-points`, `/api/calibrations`, `/api/model` | Protokoll, Datenpunkte, Kalibrierungen mit Datum und Güte, Modell mit dem Vergleich der Varianten |
| `GET /api/export/runs.csv`, `data-points.csv`, `events.csv` | CSV-Export (F45): eine Zeile je Durchgang, je Datenpunkt, je Ereignis. UTF-8, Trennzeichen Strichpunkt, Dezimalpunkt, deutsche Spaltentitel |
| alles andere | das Dashboard (`klex/api/static/`) |

Das Dashboard hat vier Ansichten: Mischen, Betriebsarten, Kalibrierung, Protokoll. Es entscheidet nie selbst, was erlaubt ist: Eine Schaltfläche ist genau dann aktiv, wenn der Status den Befehl nennt und die Verbindung steht. Not-Aus, Abbruch, Störung und Verbindungsverlust stehen in jeder Ansicht zuoberst. Alle Dateien, auch die Schrift, kommen vom Gerät; es gibt keine Anfrage ins Internet (F02).

Jedes Lebenszeichen eines offenen Dashboards geht an die Steuerung (`heartbeat`). Sind alle Dashboards geschlossen oder getrennt, bleibt es aus, und ein arbeitender Ablauf hält nach 5 Sekunden sicher an (Abschnitt 7). Mehrere Browser dürfen gleichzeitig offen sein; die Steuerung führt nie zwei Befehle gleichzeitig aus.

Nur mit dem simulierten Gerät gibt es zusätzlich die Adressen `/api/sim/...` und das Simulator-Feld im Dashboard. Mit einem echten Gerät existieren sie nicht. Die vollständige Beschreibung steht in `docs/schnittstellen.md`, Abschnitt 13.

Das Statusdisplay am Gerät führt die Steuerung selbst aus demselben Status nach: Zustand, Durchgang (zum Beispiel 3/6), letztes Delta E, bei Fertig und Abbruch der Grund (F04).

## 10. Testprotokoll

`uv run python -m klex.protokoll <Test>` führt die Tests aus Kapitel 8 mit Softwareteil durch und hängt pro Lauf einen Eintrag an `data/protokoll/testprotokoll.md` (zum Übernehmen ins Testprotokoll, Fotos von Hand) und an `testprotokoll.jsonl` (maschinenlesbar): Test, Datum und Zeit, Softwareversion (Git-Commit), durchführende Person, Simulator oder echtes Gerät, Messwerte, Bestehenskriterien mit dem Grenzwert aus den Einstellungen, Ergebnis.

| Aufruf | Wirkung |
|---|---|
| `uv run python -m klex.protokoll liste` | alle Tests und Formulare |
| `uv run python -m klex.protokoll T03 --wer "Name"` | ein Test |
| `uv run python -m klex.protokoll alle` | T02 bis T09, T11 bis T15, T17 |
| `uv run python -m klex.protokoll T12 --schritt kamera` | nur ein Schritt von T12 (`sensor`, `kamera`, `dashboard`, `ausgang`) |
| `uv run python -m klex.protokoll T01` | leeres Formular (T01, T10, T16, T18, T19, T20) |

Die Tests benutzen nur die Befehle der Steuerung, wie das Dashboard. Wo ein Mensch etwas tun oder ablesen muss (Becher wechseln, Messzylinder ablesen, Not-Aus drücken, Sensor abstecken), fragt das Programm am Gerät auf Deutsch und wartet. Im Simulator spielt der Simulator die Person, und ein frisches simuliertes Gerät wird zuerst kalibriert und trainiert. Für T13 und den Schritt `dashboard` von T12 startet das Programm den Webserver des Produkts selbst und misst an einem eigenen Anschluss, wann jede Statusmeldung eintrifft. Auf dem Pi muss der Dienst vorher angehalten sein (`sudo systemctl stop klex`), und die Befehle beginnen dort mit `.venv/bin/python -m klex.protokoll`.

## 11. Verwendete Bibliotheken (Quellenverzeichnis, Fremdleistung)

Eigenleistung ist der gesamte Code in diesem Repository. Fremdleistung sind die folgenden Bibliotheken. Die Versionen der ersten Tabelle sind die in `uv.lock` festgehaltenen; auf dem Pi kommen die Bibliotheken der zweiten Tabelle aus den Paketen von Raspberry Pi OS; Versionen und Lizenzen sind am Gerät gelesen (`dpkg-query -W` und `/usr/share/doc/<Paket>/copyright`, «Expat» dort ist die MIT-Lizenz). `pyproject.toml` nennt für sie im Extra `hw` nur Mindestversionen.

**Laufzeit, auf jedem Rechner (`pyproject.toml`, `dependencies`)**

| Bibliothek | Version | Lizenz | Wofür |
|---|---|---|---|
| NumPy | 2.5.5 | BSD-3-Clause | Felder und lineare Algebra überall |
| SciPy | 1.18.1 | BSD-3-Clause | `optimize.minimize` (Rezept, Nachdosierung), `least_squares` (Kalibrierungen), `nnls` (Absorptionsmodell) |
| scikit-learn | 1.9.1 | BSD-3-Clause | `MLPRegressor` (neuronales Netz), k-means (dominante Farben) |
| colour-science | 0.4.7 | BSD-3-Clause | Farbraumumrechnungen, CIEDE2000, Nennwerte des ColorChecker |
| OpenCV (`opencv-python-headless`) | 5.1.0.95 | Apache-2.0 | Bild verkleinern und glätten, Text auf dem Statusdisplay zeichnen |
| FastAPI | 0.165.0 | MIT | Webserver des Dashboards (bringt Starlette und Pydantic mit, BSD-3-Clause und MIT) |
| uvicorn | 0.54.0 | BSD-3-Clause | führt den Webserver aus |
| websockets | 17.4 | BSD-3-Clause | Live-Verbindung zum Dashboard |
| SQLite (Modul `sqlite3` von Python) | mit Python | Public Domain (SQLite), PSF-Lizenz (Python) | Datenbank |

**Laufzeit, nur auf dem Raspberry Pi (`pyproject.toml`, Extra `hw`, und apt)**

| Bibliothek | Version auf dem Pi des Teams | Lizenz | Wofür |
|---|---|---|---|
| picamera2 (mit libcamera 0.7.2) | 0.3.39 | BSD-2-Clause | Kamera |
| smbus2 | 0.4.3 | MIT | I2C: PCA9685 und AS7341 |
| gpiozero | 2.0.1 | BSD-3-Clause | GPIO: Not-Aus, Rührer, Display-Leitungen |
| lgpio | 0.2.2 | Unlicense (gemeinfrei) | GPIO-Zugriff auf dem Pi 5, von gpiozero benutzt |
| spidev | 3.6 | MIT | SPI: Statusdisplay |

**Dashboard im Browser (`dashboard/package.json`; im Build unter `klex/api/static` enthalten)**

| Bibliothek | Version | Lizenz | Wofür |
|---|---|---|---|
| React, React DOM | 19.3.1 | MIT | Oberfläche des Dashboards |
| Instrument Sans (über `@fontsource-variable/instrument-sans`) | 5.3.0 | SIL Open Font License 1.1 | Schrift des Dashboards, liegt im Build |

**Entwicklung**

| Werkzeug | Version | Lizenz | Wofür |
|---|---|---|---|
| Python | 3.12 (Entwicklung), 3.13 (Raspberry Pi OS) | PSF-Lizenz | |
| uv | | MIT oder Apache-2.0 | Python-Umgebung und Abhängigkeiten |
| pytest | 9.2.0 | MIT | Tests |
| ruff | 0.17.6 | MIT | Prüfung und Formatierung des Codes |
| httpx | 0.29.0 | BSD-3-Clause | Tests des Webservers |
| Vite, `@vitejs/plugin-react` | 8.4.0, 6.3.0 | MIT | Build des Dashboards |
| TypeScript | 7.0.2 | Apache-2.0 | Typprüfung des Dashboards |

Das Pflichtenheft nennt picamera2, OpenCV, NumPy, SciPy, scikit-learn, colour-science, FastAPI und SQLite. Dazu gekommen sind die Treiberbibliotheken smbus2, gpiozero, lgpio und spidev, ohne die I2C, GPIO und SPI auf dem Pi nicht ansprechbar sind, uvicorn und websockets, ohne die FastAPI weder läuft noch eine Live-Verbindung anbietet, und für das Dashboard React mit der Schrift Instrument Sans.

Für die Treiber wurden die Datenblätter und Anleitungen der Hersteller benutzt: NXP PCA9685 (Rev. 4), ams AS7341 (DS000504), DFRobot-Wiki zur DFR0523, Sitronix ST7789 und das Handbuch «The Picamera2 Library» von Raspberry Pi. Die Stellen stehen als Kommentar im jeweiligen Treiber.
