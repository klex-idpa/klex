# Session S4: Steuerung

Branch: `s4-steuerung`. Module: `klex/control`. Config groups: `dosing`, `stirring`, `selftest`, and a new group `control` if you need one. Read `_gemeinsam.md` first.

You build the part that runs the device. You call the hardware only through `klex.hal`, and vision, model, optimizer and sensor calibration only through their factories (placeholders today, real ones after S2 and S3 merge). Session S5 will put the web server and dashboard on top of what you build, so your public interface is its contract.

## Build

1. **State machine (F03, F06).** The states from `klex/control/state.py`, the allowed transitions, and a guard that actuators are only commanded in the states meant for them. Start in Leerlauf; nothing moves without a command.
2. **Controller.** One object that owns the hardware bundle and the database, runs flows in a worker thread, and offers thread-safe commands plus an observable status: current state, mode, round n of max, target, recipe, cup content, last measurement and Delta E, history of rounds of the current run, active fault or abort reason, and which commands are allowed right now (the dashboard enables buttons from that, chapter 4.2). Status changes are pushed to subscribers at once (Q06).
3. **Mixing flow (F50, F22, F23, F30 to F33, F40, F42 to F46).** Capture or direct target entry, selection, recipe with expected deviation (refuse to start when unreachable), dose one pump at a time using the pump calibration, keep the book of what is really in the cup (including after an interrupted dose), stir, settle, measure as the mean of several readings, evaluate, correct, finish. End reasons for: reached, max rounds, max volume, max time, no improvement possible, user abort, emergency stop, fault.
4. **Logging (F45).** Every round and every run goes to the database as the interface document describes. Aborts, emergency stops and faults go to the event log.
5. **Safety (F05, F60 to F63).** User abort at any time. Emergency stop: go to Abbruch, freeze the run (recipe, round, dosed amounts, last measurement), log it, show it. After release stay in Abbruch until acknowledged; no automatic restart. Faults (sensor or camera not answering, timeouts, dashboard connection lost) lead to a safe stop, are logged and shown. For the lost connection provide a heartbeat that S5 calls and a timeout that only matters while a run is active.
6. **Data capture mode (F51).** Dose given or random recipes, measure, store recipe and measurement as a data point, several points cumulatively in one cup (measure after every addition), stop at the volume limit and ask for a cup change.
7. **Self test (F52, Soll).** Reference card patches that are reachable as targets (three per run by default), full mixing flow for each, wait for the confirmed cup change before each target, summary at the end.
8. **Calibration flows (F53).** Guided, step by step, each result stored with a date: pump (run the chosen pump for a fixed time, user enters the measured amount, compute flow rate; repeated runs also give the afterflow), camera (reference card in the box, capture, matrix), sensor (dark, white, reference patches, matrix). The active calibrations are loaded at start.
9. **Status display (F04).** Drive the display interface from the status: state text, round as n/max, last Delta E, and the reason on abort or fault.
10. **Demo.** `uv run python -m klex.control.demo` runs a complete mixing run in the simulator and prints the states and rounds.

Write the public interface of the controller as a new section in `docs/schnittstellen.md` (commands, status fields, events, threading rules). S5 starts from that text.

## Done when

The general done rules hold, and tests in the simulator show: a full run ends in Fertig for a reachable target; an unreachable target never starts a pump; each of the limits of F44 ends the run with its own reason and the cup never exceeds 100 ml; emergency stop during dosing and during stirring stops the actuators, the run is frozen and logged, and nothing moves after release until acknowledged (T11); sensor missing, camera missing and missed heartbeat each end in a safe stop with a logged fault and the device is usable again afterwards (T12); data capture stores five cumulative points (T15); after a restart no pump runs without a command (T02).
