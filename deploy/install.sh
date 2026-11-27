#!/usr/bin/env bash
# Sets up kleX on a fresh Raspberry Pi OS (64 bit, Debian 13 Trixie) on a
# Raspberry Pi 5. Run it as the normal user inside the cloned repository:
#
#     ./deploy/install.sh
#
# It asks for the sudo password where root is needed. Safe to run again: every
# step checks or overwrites, nothing is added twice.
#
# What it does: system packages, I2C and SPI on, user groups, uv, the Python
# environment, the systemd service and the daily backup timer. It does not
# set up the WLAN access point (deploy/wlan-ap.sh) and does not start pumps.

set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_USER="${SUDO_USER:-$USER}"

if [ "$(id -u)" -eq 0 ]; then
    echo "Bitte als normaler Benutzer starten, nicht als root und nicht mit sudo." >&2
    exit 1
fi

step() { printf '\n== %s\n' "$1"; }

step "Systempakete"
# The hardware libraries come from apt: picamera2 is tied to the libcamera of
# the system Python and must not be installed with pip.
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
    python3-picamera2 python3-smbus2 python3-gpiozero python3-lgpio python3-spidev \
    python3-venv i2c-tools git curl ca-certificates

step "I2C und SPI einschalten"
# 0 means "enable" in raspi-config.
sudo raspi-config nonint do_i2c 0
sudo raspi-config nonint do_spi 0

step "Benutzergruppen"
for group in i2c spi gpio video; do
    if getent group "$group" >/dev/null; then
        sudo usermod -aG "$group" "$RUN_USER"
    fi
done

step "uv"
export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
fi
uv --version

step "Python-Umgebung"
# Built on the system Python with its site packages, so that picamera2,
# libcamera, gpiozero, lgpio, spidev and smbus2 from apt are visible. The
# script pins the interpreter for uv and checks the result.
"$DIR/deploy/python-env.sh"
cd "$DIR"
.venv/bin/python - <<'PY'
import importlib

for name in ("picamera2", "smbus2", "gpiozero", "lgpio", "spidev", "cv2", "klex"):
    importlib.import_module(name)
    print(f"  {name}: ok")
PY

step "Datenordner"
mkdir -p "$DIR/data"

step "Dienst und Sicherung"
for unit in klex.service klex-backup.service klex-backup.timer; do
    sed -e "s|@USER@|$RUN_USER|g" -e "s|@DIR@|$DIR|g" "$DIR/deploy/$unit" \
        | sudo tee "/etc/systemd/system/$unit" >/dev/null
done
sudo systemctl daemon-reload
sudo systemctl enable klex.service klex-backup.timer
sudo systemctl start klex-backup.timer

# On a fresh Raspberry Pi OS (Debian 13, Pi 5) both buses appear at once and
# the first user is already in all groups, so usually nothing is left to do.
# The service gets its groups from the unit anyway; only shell sessions that
# were open before a group was added lack it until the next login.
missing=""
for node in /dev/i2c-1 /dev/spidev0.0; do
    [ -e "$node" ] || missing="$missing $node"
done
new_groups=""
for group in i2c spi gpio video; do
    if getent group "$group" >/dev/null && ! id -nG | tr ' ' '\n' | grep -qx "$group"; then
        new_groups="$new_groups $group"
    fi
done

cat <<TEXT

Fertig. Nächste Schritte:
  1. Hardware einzeln prüfen: docs/installation.md, Abschnitt Inbetriebnahme.
  2. WLAN des Geräts einrichten: ./deploy/wlan-ap.sh
Der Dienst klex ist eingerichtet und startet ab dem nächsten Einschalten von selbst.
  Sofort starten: sudo systemctl start klex
  Zustand:        systemctl status klex
  Meldungen:      journalctl -u klex -f
TEXT
if [ -n "$missing" ]; then
    echo
    echo "NEUSTART NÖTIG: es fehlt$missing. Danach sind I2C und SPI da (sudo reboot)."
elif [ -n "$new_groups" ]; then
    echo
    echo "Neu dazugekommene Gruppen:$new_groups. Für die Skripte in tools/ einmal ab- und wieder anmelden."
else
    echo "Ein Neustart ist nicht nötig."
fi
