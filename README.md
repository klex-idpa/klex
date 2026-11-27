# kleX

kleX ist ein Tischgerät, das eine Farbe erfasst und sie aus fünf Flüssigkeiten nachmischt. Eine Kamera in der Fotobox erkennt die Farben eines Gegenstands, fünf Peristaltikpumpen dosieren Cyan, Magenta, Gelb, Schwarz und Wasser in einen Becher, ein Spektralsensor misst die Mischung, und die Software korrigiert sie in einer begrenzten Zahl von Durchgängen.

Die Software läuft vollständig lokal in Python auf einem Raspberry Pi 5. kleX ist eine IDPA (BM2 Technik, BSA Aarau). Verbindlich ist das Pflichtenheft unter `docs/kleX_Pflichtenheft.pdf`.

## Installation

Voraussetzung ist [uv](https://docs.astral.sh/uv/). Python 3.12 wird von uv selbst bereitgestellt.

```bash
git clone git@github.com:klex-idpa/klex.git
cd klex
uv sync
```

Auf dem Raspberry Pi kommen die Hardware-Bibliotheken dazu:

```bash
uv sync --extra hw
```

## Tests

```bash
uv run pytest
uv run ruff check
```

Alle Tests laufen gegen das simulierte Gerät und brauchen keine Hardware.

## Simulator

Jede Hardware-Komponente gibt es zweimal: als echten Treiber und als Simulation hinter derselben Schnittstelle. Die Umgebungsvariable `KLEX_HW` wählt aus:

| Wert | Bedeutung |
|---|---|
| `sim` | simuliertes Gerät (Standard auf jedem Rechner ausser dem Pi) |
| `real` | echte Treiber (Standard auf dem Pi) |

Das simulierte Gerät hat einen Becher, Flüssigkeiten mit plausiblem Farbverhalten, Pumpen mit leicht abweichender Fördermenge und Nachlauf, einen rauschenden Sensor und eine Kamera mit Farbfehler. Kalibrierung und Korrektur haben also etwas zu tun.

Eine Vorführung mischt eine Zielfarbe im simulierten Gerät:

```bash
uv run python -m klex.hal.sim.demo            # Standardfarbe
uv run python -m klex.hal.sim.demo "#7d6b3a"  # eigene Zielfarbe als Hex
```

Die Zeit ist im Simulator virtuell: Ein Vorgang von mehreren Minuten läuft in Millisekunden ab. Mit `KLEX_SIM_SPEED=1` läuft er in Echtzeit, mit `KLEX_SIM_SPEED=10` zehnmal schneller.

## Einstellungen

Alle Grenzwerte und Zeiten (Delta-E-Grenzwert, Volumen, Anzahl Durchgänge, Rühr- und Beruhigungszeit und weitere) stehen in `klex/config.py`. Ohne Codeänderung lassen sie sich in einer TOML-Datei überschreiben:

```toml
[mixing]
delta_e_limit = 4.0
max_rounds = 5

[stirring]
stir_time_s = 15
```

Die Datei liegt unter `data/klex.toml` oder an dem Ort, den `KLEX_CONFIG` nennt. `KLEX_DATA_DIR` legt den Datenordner fest (Standard `data/`). Dort liegen auch Datenbank, Modelle und Exporte.

## Aufbau

| Modul | Inhalt |
|---|---|
| `klex/hal` | Hardware-Abstraktion, Simulator, Platz für die echten Treiber |
| `klex/vision` | Bildverarbeitung: Kamerakalibrierung, dominante Farben |
| `klex/color` | Farbmathematik, Delta E 2000, Mischmodell, Optimierer, Sensorkalibrierung |
| `klex/control` | Zustandsautomat und Abläufe |
| `klex/api` | Webserver, Dashboard, Datenbank |

Die Schnittstellen zwischen den Modulen beschreibt `docs/schnittstellen.md`. Die Anforderungen mit ihren IDs stehen in `docs/anforderungen.md`.
