# Session S5: Schnittstelle und Dashboard

Branch: `s5-dashboard`. Module: `klex/api` (everything except `db.py`, which stays S1's; ask before changing its schema), plus a new top-level folder `dashboard/` for the frontend source. Config group: a new group `api`. You may edit `pyproject.toml`, `uv.lock` and the CI workflow for what this brief needs. Read `_gemeinsam.md` first.

S1 to S4 are merged. Your contract is section 12 of `docs/schnittstellen.md`: the Controller with its commands, status snapshot, allowed commands and heartbeat. You build no device logic. If the Controller lacks something the dashboard needs, message the conductor; do not work around it in the API.

## Build

1. **Web server (F02).** FastAPI app, started with `python -m klex.api` (this is what the systemd unit from S6 runs), creating the hardware from `KLEX_HW`, the database and one Controller. REST endpoints for every Controller command and for reading data (runs, rounds, data points, calibrations, events, the model comparison report). Commands that are not allowed in the current state return a clear error, they never reach the hardware.
2. **Live status (Q06).** A WebSocket that pushes the Controller status on every change, so the dashboard shows state changes within one second. The dashboard sends the heartbeat the Controller expects while it is open, and the server handles several open browsers sensibly.
3. **CSV export (F45).** Runs with their rounds, data points and the event log, each as a CSV download.
4. **Dashboard, four views as in chapter 4.2 of the Pflichtenheft** (see the "Dashboard" paragraph in `docs/anforderungen.md`):
   - **Mischen:** capture from the photo box and pick one of the dominant colours, or enter a target as hex, RGB or CIELAB (F13); recipe with amounts per liquid and the expected deviation; a clear message when the target is not reachable (F22); start and abort; live state, round n of max, Delta E per round, and the target next to the measured colour as two colour fields; the result and "Neuer Vorgang" at the end.
   - **Betriebsarten:** data capture (F51) and self test (F52) with their prompts (cup change) and summaries; a way to retrain the model from the collected data and to see the comparison of the two model variants.
   - **Kalibrierung:** the guided flows for pumps, camera and sensor (F53), each showing the date and quality of the active calibration.
   - **Protokoll:** history of runs with their rounds, the event log, and the exports.
   - Emergency stop and faults appear as a message in every view, with the acknowledge button only in the state Abbruch (F62). Buttons are enabled only when the Controller lists the command as allowed.
5. **Frontend stack.** React, Vite and TypeScript in `dashboard/`, built to static files that FastAPI serves. The Pi has no internet and no Node: commit the built files (for example under `klex/api/static/`) and add a CI step that fails when the committed build is not what the source produces. No external requests at runtime: no CDN, no web fonts from the internet.
6. **Design.** German text, Swiss spelling. It is operated from a laptop next to the device, and also has to work on a phone. Quiet and clear: the colour fields and the current state are the main things on the screen. No rounded pill badges for status; use a muted line of facts joined by " · " and colour a word only when it needs attention. Motion only as plain fades of 300 to 500 ms. Load the `frontend-design` skill before designing. Light and dark both fine, pick one direction and do it well.
7. **Status display.** Nothing to build; the Controller drives it. Check in a test that the display text and the dashboard state agree (T13).

## Verify in a real browser

Start the server with `KLEX_HW=sim` and drive the dashboard with Playwright at widths 1440 and 375: a full mixing run from direct target entry to Fertig, an unreachable target, an abort during dosing with acknowledge, a simulated emergency stop, the pump calibration flow, data capture with a cup change, and a CSV download. Look at the screenshots yourself and fix what looks broken or cramped. Keep the screenshots out of git.

The simulator runs on a virtual clock; choose a speed at which a person can follow a run in the browser (`KLEX_SIM_SPEED`), and say in your report how to start the demo.

## Done when

The general done rules hold; API tests cover every endpoint including refused commands; a test shows a status change arriving over the WebSocket within one second; the browser checks above pass at both widths; `KLEX_HW=sim uv run python -m klex.api` gives a working dashboard on a normal machine; and your section of `docs/schnittstellen.md` lists the endpoints.
