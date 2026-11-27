#!/usr/bin/env bash
# Builds the Python environment of the device in <repo>/.venv. Called by
# deploy/install.sh; safe to run again.
#
# The environment must sit on the Python of the system and must see the
# system site packages, because picamera2 and the libcamera bindings exist
# only there (from apt). uv is free to pick another interpreter for a project
# and then throws an existing .venv away, so this script
#   1. tells uv which interpreter to use and forbids it to download one,
#   2. checks afterwards that the environment is still the one it built.
#
#     ./deploy/python-env.sh                    on the Pi: /usr/bin/python3
#     KLEX_PYTHON=/path/to/python3.13 ./deploy/python-env.sh   (CI, tests)
#
# On the device start programs with .venv/bin/python, not with "uv run":
# uv run installs the development tools as well and needs the internet.

set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${KLEX_PYTHON:-/usr/bin/python3}"
export PATH="$HOME/.local/bin:$PATH"

if [ ! -x "$PYTHON" ]; then
    echo "Python-Interpreter $PYTHON fehlt." >&2
    exit 1
fi
if [ -f "$DIR/.python-version" ]; then
    # A pin file makes every later uv command rebuild .venv on that version,
    # without the system packages. The repository must not contain one.
    echo "Im Projektordner liegt eine Datei .python-version. Bitte entfernen:" >&2
    echo "Sie lässt uv die Umgebung des Geräts mit einer anderen Python-Version neu bauen." >&2
    exit 1
fi

version_of() { "$1" -c 'import sys; print("%d.%d" % sys.version_info[:2])'; }
WANTED="$(version_of "$PYTHON")"

export UV_PYTHON="$PYTHON"
export UV_PYTHON_DOWNLOADS=never

environment_ok() {
    [ -x "$DIR/.venv/bin/python" ] \
        && grep -q '^include-system-site-packages = true' "$DIR/.venv/pyvenv.cfg" \
        && [ "$(version_of "$DIR/.venv/bin/python")" = "$WANTED" ]
}

cd "$DIR"
if ! environment_ok; then
    uv venv --clear --python "$PYTHON" --system-site-packages .venv
fi
if ! uv sync --locked --no-dev; then
    echo "uv sync ist fehlgeschlagen. Passt Python $WANTED zu requires-python in pyproject.toml?" >&2
    exit 1
fi
if ! environment_ok; then
    echo "Die Python-Umgebung ist nicht mehr die gebaute: erwartet Python $WANTED" >&2
    echo "mit Systempaketen, gefunden:" >&2
    grep -E '^(version|version_info|include-system-site-packages)' .venv/pyvenv.cfg >&2 || true
    exit 1
fi
echo "Python-Umgebung: Python $WANTED mit Systempaketen in $DIR/.venv"
