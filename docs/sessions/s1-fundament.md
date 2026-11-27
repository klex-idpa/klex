# Session S1: Fundament

Branch: `s1-fundament`. Conductor: session `klex`. Read `CLAUDE.md` and `docs/anforderungen.md` first.

## Goal

Build the base that sessions S2 (vision), S3 (mixing model and optimizer), S4 (control), S5 (API and dashboard) and S6 (real drivers) will build on in parallel. After this session those sessions must be able to work without touching each other's files, and all of them must be able to run against a simulated device.

The most important output is the set of interfaces. They are frozen once this branch is merged, so think about what S2 to S6 need from them before writing them.

## Build

1. **Project skeleton.** `pyproject.toml` (uv, Python 3.12), `ruff` and `pytest` config, package `klex` with the modules `hal`, `vision`, `color`, `control`, `api`, a GitHub Actions workflow that runs ruff and pytest on every push and pull request, and a `.gitignore` update if needed. Hardware-only dependencies (picamera2 and the like) go in an optional extra so the project installs on a normal Linux machine.

2. **Config (`klex/config.py`).** One typed settings object holding every "vorläufig" value from `docs/anforderungen.md` (Delta E limit 5, unreachable threshold 10, lightness offset 5, first mix 50 ml, max volume 100 ml, max rounds 6, max total time 10 min, measurements per reading 10, stir and settle times, and so on), the five channel names, and paths for the data directory. Loadable from a file so values can change without a code change.

3. **Hardware abstraction (`klex/hal`).** Interfaces (typing Protocols or ABCs) for: pump bank (five channels, run one channel for a time, stop all), stirrer (on, off), colour sensor (AS7341: the spectral channels plus clear and NIR, own LED on and off), camera (capture an RGB frame with fixed settings), status display (state text, round as n/max, last Delta E, reason), emergency-stop input (pressed or not, plus a way for the control layer to be notified). A `Hardware` bundle and a factory that returns the simulated or real set from `KLEX_HW`. The real drivers are S6's job: leave a clear place for them, do not write them.
   - The pump bank itself must refuse to run two pumps at once (F30) and must output nothing until explicitly initialised (F06).
   - Every component can report a fault (missing, timeout) in a uniform way, because F63 needs it.

4. **Simulated device (`klex/hal/sim`).** One shared virtual world that all simulated components read and write:
   - A cup that knows the volume of each of the five liquids in it.
   - Liquids with physically plausible colour behaviour: each liquid has an absorption value per sensor channel, absorbance adds up with concentration (Beer-Lambert style), so cyan, magenta, yellow and black darken and tint, and the fifth channel (water) dilutes. Plausible is enough; this is not real Ecoline data.
   - Pumps with a true flow rate per channel that differs slightly from nominal, a small afterflow, and noise, so that calibration (F31, F53) has something to find.
   - A sensor that returns channel values for the current cup content with measurement noise, with dark and white readings available for F41.
   - A camera that renders a synthetic frame: either an object with a few flat colours or a reference colour card with known patches, with a camera response that is not identity, so that the calibration matrix in S2 has something to correct.
   - A stirrer that matters: readings taken without stirring after a dose are off, so F33 and T09 can be tested.
   - Fault injection: emergency stop pressed and released, sensor missing, camera missing, timeouts.
   - Time must be controllable (a fake clock or a speed factor) so tests of a ten-minute run finish in milliseconds.

5. **Colour maths (`klex/color`).** A CIELAB value type, conversions between hex, sRGB and CIELAB, and Delta E 2000 using `colour-science` (F42). Pick one white point and observer, use it everywhere, and document it. Tested against published CIEDE2000 reference pairs.

6. **Seams for S2, S3 and S4.** Define the interfaces, with a deliberately simple working placeholder behind each, so S4 can build the whole flow before S2 and S3 are merged:
   - Mixing model: predict CIELAB from the five fractions; fit from data points; save and load.
   - Optimizer: first recipe for a target (with F23 lightening, F21 constraints, expected Delta E for F22), and a correction given the current cup content (F43, only adding, volume limit), which can also answer "no addition improves it" (F44).
   - Vision: calibrate from a reference card frame; dominant colours of a frame as CIELAB with their share.
   - Sensor calibration: dark, white, reference patches to a matrix; convert a raw reading to CIELAB.

7. **Database (`klex/api/db` or similar).** SQLite schema and a small access layer for: calibrations (pump, camera, sensor, each with date, F53), data points (recipe plus measurement, F51), runs and their rounds (timestamp, target colour, dosed amounts, measurement, Delta E, result or abort reason, F45), and an event log (emergency stop, faults, aborts, F61, F63). Plain `sqlite3` is enough. Include a schema version.

8. **`docs/schnittstellen.md`.** In German: every interface from points 3, 6 and 7 with a short description, the data types, the units (ml, seconds, CIELAB), and which session owns the implementation.

9. **`README.md`.** In German, short for now: what kleX is, how to install with uv, how to run the tests and the simulator.

## Not in this session

Real drivers, the real vision, model and optimizer code, the state machine, the web server and the dashboard. Placeholders only where point 6 asks for them.

## Done when

- `uv run pytest` and `uv run ruff check` pass locally and in GitHub Actions.
- A test or a small demo script doses a recipe into the simulated cup one pump at a time, stirs, reads the sensor and gets a CIELAB value that moves in the expected direction when more of a colour is added.
- Tests cover: two pumps at once is refused, no pump output before initialisation, emergency stop in the simulator stops the pumps, Delta E 2000 matches reference values, the database round trip for each table.
- `docs/schnittstellen.md` is complete enough that S2, S3, S4 and S6 could start from it without reading your code.
- The branch is pushed and you have messaged the conductor (`klex`) with: what exists, how you verified it, the interface decisions you made and why, and anything you were unsure about.
