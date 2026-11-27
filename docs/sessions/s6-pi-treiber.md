# Session S6: Pi und echte Treiber

Branch: `s6-pi-treiber`. Module: `klex/hal/real`, plus new top-level folders `deploy/` and `tools/`. Config group: `wiring`. You may edit the `hw` extra in `pyproject.toml` (and `uv.lock`). Read `_gemeinsam.md` first.

There is no Raspberry Pi reachable yet. Write everything against the datasheets, test what can be tested with fake buses, and prepare one smoke test per component that the conductor runs on the real Pi later. Look up every protocol detail in the manufacturer documentation on the web; do not rely on memory for pulse widths, register addresses or timing.

Target: Raspberry Pi 5 (8 GB), current Raspberry Pi OS (64 bit). Mind that the Pi 5 needs the newer GPIO stack (gpiozero with lgpio; RPi.GPIO does not work).

## First, because the owner needs it this afternoon

`tools/pumpentest.py`: a standalone script (only needs a Python I2C library that is on Raspberry Pi OS or one `pip install`) for the first real test of Pi, PCA9685 and one DFRobot DFR0523 pump on channel 0: scan the I2C bus and report whether the PCA9685 answers at its address, set the PWM frequency for servo-style signals, then on explicit subcommands: stop, forward for N seconds, reverse for N seconds, timed dose. It always ends with the stop signal and switches the output off on exit and on Ctrl-C. Verify the DFR0523 signal values (frame rate, pulse width for stop, range for both directions, supply voltage) in the DFRobot documentation and quote them in the script header. Push this first as its own commit and message the conductor so it can be used before the rest is done. Also write `docs/pumpentest.md` in German: the wiring from chapter 4.3 of the Pflichtenheft as a short checklist (pump power from the 5 V supply, never from the Pi; common ground; PCA9685 VCC at 3.3 V; V+ empty) and the commands.

## Then

1. **Pump bank (F30, F31, F06).** PCA9685 over I2C, five channels, the interface and safety rules of the HAL (one pump at a time, nothing before initialise, outputs fully off rather than "stop pulse" when disarmed, a per-channel trim for the stop pulse in config).
2. **Colour sensor (F40).** AS7341 over I2C: both SMUX halves to get all eight spectral channels plus clear and NIR, fixed gain and integration time from config, the onboard LED on and off, saturation detection reported as a fault.
3. **Camera (F10).** Camera Module 3 with picamera2: all automatic control off, the fixed values S2 defines in config (exposure, analogue gain, colour gains, lens position), returns an RGB frame.
4. **Status display (F04).** 1.54 inch SPI LCD. The exact part is not known; assume an ST7789 with 240 x 240 pixels, keep controller and pins in config, and render the text with a readable large font.
5. **Emergency stop input (F60).** GPIO input with the safe polarity: a broken wire must read as "pressed". Debounced, with the notification the HAL defines.
6. **Stirrer (F33).** How the stirrer is switched is not decided in the Pflichtenheft. Implement a switched output that can be either a GPIO pin or a PCA9685 channel at full duty (for a MOSFET or relay), chosen in config, and say so in your report.
7. **`create_real_hardware`** wires it all up; a component that does not answer is reported as a fault, it does not crash the start.
8. **Deployment (`deploy/`, F02, Q04, Q05).** An install script for a fresh Raspberry Pi OS (packages, uv, enabling I2C, SPI and the camera), a systemd unit that starts the software at boot without keyboard or screen, a script that sets up the Pi's own WLAN access point with a fixed address and no internet (NetworkManager on current Raspberry Pi OS), and a backup script that copies calibrations, models and logs out of the data directory (Q05). The web server entry point does not exist yet (S5): start `python -m klex.api` and leave it at that. Everything idempotent, nothing run by you.
9. **Smoke tests (`tools/`).** One small script per component (sensor read ten times, camera capture to a file, display test pattern, emergency stop live state, stirrer on and off) for the bring-up on the real device.
10. **`docs/installation.md`** in German: from a blank SD card to a running device, including the first calibration order.

## Done when

The general done rules hold (the real drivers are tested with fake I2C, SPI and GPIO objects; no hardware library is imported in simulation mode), `tools/pumpentest.py` was delivered first, and your report lists every assumption about hardware that somebody has to confirm at the device.
