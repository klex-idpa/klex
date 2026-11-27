# Session S7: Tests und Doku

Branch: `s7-tests-doku`. Module: a new package `klex/protokoll` (test protocol runner), the `docs/` folder except `docs/sessions/` and the Pflichtenheft, and `README.md`. Config group: a new group `protokoll` if needed. Read `_gemeinsam.md` first.

S1 to S4 and S6 are merged. S5 (web server and dashboard, branch `s5-dashboard`) is still running: do everything that does not describe the dashboard first, and message the conductor when only the dashboard parts are left. The conductor tells you when S5 is in main.

The project is handed in on 04.01.2027. The documents you write are part of the graded deliverable (Pflichtenheft chapter 9.1), so they must be correct against the code as it is, not against the plan. Read the code before describing it. All documents in German, Swiss spelling, no em dashes.

## Part 1: test protocol runner (chapter 8)

A command (`uv run python -m klex.protokoll <test>` and `alle`) that carries out the tests with a software part and writes one protocol entry per run: test ID, date and time, software version (git commit), who ran it (asked or passed as an option), simulator or real device, the measured values, the pass criterion with the limit from config, and the result. Entries are appended as Markdown under the data directory and as machine-readable data, so the team can paste them into the Testprotokoll and add photos.

- Fully automatic in simulation and on the device: T04 (use `klex.vision.repeatability`), T05, T06 (use `klex.color.training`), T07, T08, T09, T15, T17.
- Guided on the device, automatic in simulation, where a person has to do or read something (the runner prompts in German and waits; in simulation the simulator plays the person): T02, T03 (person reads the measuring cylinder and types the amount), T11 (person presses and releases the emergency stop), T12 (person unplugs sensor, camera; the dashboard part of T12 and T13 need S5), T14 (timing of the full run).
- Use the Controller and the existing modules; do not reimplement device logic. Where a test needs something the Controller does not offer, message the conductor.
- T01, T10, T16, T18, T19, T20 are hardware, mechanics or liquids: provide only an empty protocol form for each (what to do, what to note), no code.
- Tests in the simulator for the runner itself, in both optics modes.

## Part 2: documents (chapter 9.1, the rows owned by "Software")

1. **Softwarebeschreibung = `README.md`** (chapter 9.1 says it lives as README and is taken over into the product documentation): architecture and modules, state machine (with a diagram in Mermaid), calibration procedures for pumps, camera and sensor, mixing model and optimizer with the formulas of chapter 4.2 as they are really implemented (including what changed against the Pflichtenheft and why, see below), correction loop and its limits, database schema, interface to the dashboard, and the list of libraries used as third-party work (Quellenverzeichnis) with version and licence: everything in `pyproject.toml`, including uvicorn, websockets, smbus2, gpiozero, lgpio, spidev, which the Pflichtenheft's list does not name.
2. **`docs/installation.md`** exists (S6). Check it against the code, complete it (dashboard address and port once S5 is merged, first calibration order), do not rewrite it.
3. **`docs/bedienung.md`**: the software part of the operating and maintenance manual: switching on, connecting the laptop to the device WLAN, the four dashboard views, a mixing run step by step, status display, emergency stop and acknowledge, cup change, the faults and what to do, backup and export. Dashboard parts after S5.
4. **`docs/kalibrierung.md`**: step by step for the team at the device: pump calibration per channel, camera calibration with the reference card, sensor calibration, data capture with the collection plan, retraining and reading the model comparison. This is what Niklas and Dijar will follow in the first real session.
5. **`docs/abweichungen.md`**: a short, honest list for the project journal of where the software differs from the Pflichtenheft or interprets it, each with the reason. At least: model input is the cup content in ml and the model can represent "colour by shares" and "colour by light path"; "erwartete Abweichung" (F22) is judged against the real target; the absorption model is the primary variant and the neural net the comparison; values that are our own assumptions (list them from `klex/config.py`); Python 3.13 on the Pi; the simulator panel in the dashboard; anything else you find while reading the code. Also list what is not built (Kann items) and what is built but not yet verified on real hardware.
6. **`docs/schnittstellen.md`**: fix what is out of date across sections (the ownership table in chapter 1, the settings groups, the hal to vision import S6 added). You may edit all sections for consistency, without changing any interface.

## Part 3: cleanup (M5 "Code bereinigen")

Read through the whole code base once for leftovers: stale docstrings that still say "placeholder" (for example `klex/hal/sim/demo.py`), dead code, TODOs, comments that narrate changes, English text shown to the user, em dashes. Report code problems you find outside your module to the conductor instead of fixing them, except pure comment and docstring fixes, which you may make anywhere.

## Done when

The general done rules hold; `uv run python -m klex.protokoll alle` passes in simulation in both optics modes and writes complete entries; every document above exists and matches the code; and your report lists every requirement ID from `docs/anforderungen.md` with one of: built and tested in simulation, built and waiting for the real device, not built (with reason). That table also goes into `docs/abweichungen.md` or its own file.
