# kleX

Software for kleX, a school project (IDPA, BM2 Technik, BSA Aarau, due 04.01.2027): a tabletop device that captures a colour, mixes it from five liquids with peristaltic pumps, measures the mix with a spectral sensor and corrects it in bounded rounds. Everything runs locally in Python on a Raspberry Pi 5.

- Binding spec: the Pflichtenheft v1.1. It is not part of this public repository (it holds the full names of the team and the supervisor). A local copy belongs at `docs/kleX_Pflichtenheft.pdf`, which git ignores; never add it. Working extract with all requirement IDs: `docs/anforderungen.md`. Read the extract before any work.
- Session briefs: `docs/sessions/`. Interfaces between modules: `docs/schnittstellen.md` (written by session S1).

## How work is organised

The software is built in sessions S0 to S7. A conductor session named `klex-0-leitung` starts each session, reviews its branch and merges it into `main`.

- Work only on your session's branch (`s1-fundament`, `s2-bildverarbeitung`, ...). Never commit to `main`, never merge, never force push.
- Stay inside your brief. If you need something outside it, or an interface in `klex/hal/` or `docs/schnittstellen.md` has to change, message the conductor (SendMessage to `klex-0-leitung`) and wait. Do not edit another session's module.
- Never ask the owner questions in your own session; nobody is watching it. Decide what the Pflichtenheft or this file already decides, and send everything else to the conductor.
- When done: push the branch, then message `klex-0-leitung` with what was built, how you verified it, and anything left open.

## Rules for the code

- Python 3.12 or 3.13 (the Raspberry Pi runs 3.13; no `.python-version` file, see `deploy/python-env.sh`), managed with `uv`. No syntax or library feature that only one of the two has. Lint and format with `ruff`. Tests with `pytest`. `uv run pytest` and `uv run ruff check` must pass before every push.
- One package `klex` with five modules, as in chapter 4.2 of the Pflichtenheft: `hal` (hardware abstraction), `vision` (image processing), `color` (colour maths, mixing model, optimizer), `control` (state machine and flows), `api` (web server, database access, dashboard).
- Every hardware component has a real driver and a simulated one behind the same interface. `KLEX_HW=sim` (default off the Pi) or `KLEX_HW=real` picks them. Everything above `hal` must run and be tested in simulation, with no hardware imports at module load.
- Every value the Pflichtenheft marks "vorläufig" lives in `klex/config.py`. No such number is written anywhere else.
- Safety comes before features (F06, F30, F60 to F63): no actuator signal before initialisation, one pump at a time, every fault ends in a safe stop, nothing restarts on its own.
- Only "Muss" and "Soll" requirements are built. "Kann" items (load cell, rod stirrer) are not.
- Libraries allowed by the Pflichtenheft: picamera2, OpenCV, NumPy, SciPy, scikit-learn, colour-science, FastAPI, SQLite. Ask the conductor before adding another runtime dependency.

## Language and style

- Code identifiers, comments and commit messages in English. Dashboard text, README and guides in German (Swiss spelling: "ss", never "ß").
- State names are the German ones from F03, used as enum values and shown to the user: Leerlauf, Erfassen, Auswahl, Rezept, Dosieren, Rühren, Messen, Bewerten, Korrigieren, Fertig, Abbruch.
- Never use em dashes anywhere (code, comments, UI text, docs, commits). Reword instead.
- UI: no rounded pill badges, quiet motion only (plain fades, 300 to 500 ms).
- Comments say why, not what. No comments that narrate the change.

## Commits

- Small commits. The subject names the requirement IDs it covers, for example `F30 F31: timed dosing with calibrated flow rate`. The commit history is the project's proof of work (Pflichtenheft chapter 4.2).

## The real device

The team's Raspberry Pi 5 is reachable from this machine as `ssh klex-pi '<command>'` (a shared, persistent connection, so calls return at once). The repository lives there in `~/klex`, installed with `deploy/install.sh`.

- Looking is free for every session: reading logs, versions, I2C scans, files, `systemctl status`, running the test suite or a smoke test that moves nothing.
- Nothing that moves or powers anything (pumps, stirrer, relay, any `tools/*test.py` that switches an output, the `klex` service with `KLEX_HW=real`) unless the conductor has told you that the owner is at the device right now. A pump may be wired with liquid in the tubes.
- No reboot, no shutdown, no system configuration by hand, no WLAN access point setup (`deploy/wlan-ap.sh` cuts the home network): ask the conductor.
- Code reaches the device through git or the conductor, not by editing files on the Pi. If you test a branch there, use a separate checkout under `~/klex-wt/<branch>` and remove it afterwards; `~/klex` stays on `main`.
- Write down what the real device showed (versions, timings, anything the documents mark "noch zu bestätigen") in your report, with the command that showed it.
