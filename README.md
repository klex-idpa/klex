# kleX

kleX ist ein Tischgerät, das eine Farbe erfasst und sie aus fünf Flüssigkeiten nachmischt. Eine Kamera in der Fotobox erkennt die Farben eines Gegenstands, fünf Peristaltikpumpen dosieren Cyan, Magenta, Gelb, Schwarz und Wasser in einen Becher, ein Magnetrührer vermischt, ein Spektralsensor misst die Mischung, und die Software korrigiert sie in einer begrenzten Zahl von Durchgängen.

Die Software läuft vollständig lokal in Python auf einem Raspberry Pi 5. kleX ist eine IDPA (BM2 Technik, BSA Aarau). Verbindlich ist das Pflichtenheft kleX v1.1 (im Projektordner des Teams, nicht in diesem Repository).

Die ausführliche Dokumentation liegt im Ordner `docs/`:

| Dokument | Inhalt |
|---|---|
| [`docs/softwarebeschreibung.md`](docs/softwarebeschreibung.md) | Softwarebeschreibung: Aufbau, Zustandsautomat, Kalibrierung, Mischmodell, Optimierer, Korrekturkreislauf, Datenbank, Schnittstelle zum Dashboard, verwendete Bibliotheken |
| [`docs/installation.md`](docs/installation.md) | Installation und Inbetriebnahme auf dem Raspberry Pi |
| [`docs/bedienung.md`](docs/bedienung.md) | Bedienung und Wartung, Softwareteil |
| [`docs/kalibrierung.md`](docs/kalibrierung.md) | Kalibrierung, Datenerfassung und Modelltraining Schritt für Schritt |
| [`docs/abweichungen.md`](docs/abweichungen.md) | Abweichungen vom Pflichtenheft und Stand jeder Anforderung |
| [`docs/testformulare.md`](docs/testformulare.md) | leere Protokollformulare für die Tests ohne Softwareteil |
| [`docs/schnittstellen.md`](docs/schnittstellen.md) | Schnittstellen zwischen den Modulen, für die Entwicklung |
| [`docs/anforderungen.md`](docs/anforderungen.md) | Auszug aller Anforderungen mit ihren IDs |
| [`docs/pumpentest.md`](docs/pumpentest.md) | erster Test von Pi, PCA9685 und einer Pumpe |

## Schnellstart am Entwicklungsrechner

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
