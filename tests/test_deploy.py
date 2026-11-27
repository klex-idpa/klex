"""Guards on the deployment files (Q04, Q05). The scripts themselves need a
Pi; the CI job ``device-env`` runs the environment script for real."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "deploy"
DEVICE_GUIDES = ("installation.md", "bedienung.md", "kalibrierung.md")


def test_no_python_pin_file():
    # With a .python-version, uv rebuilds the device environment on that
    # version and drops the system site packages, and picamera2 with them.
    assert not (ROOT / ".python-version").exists()


def test_install_builds_the_environment_through_the_checked_script():
    install = (DEPLOY / "install.sh").read_text()
    assert '"$DIR/deploy/python-env.sh"' in install
    # No uv project command outside the script that pins the interpreter.
    assert not re.search(r"^\s*uv (sync|run|venv)", install, flags=re.MULTILINE)
    env = (DEPLOY / "python-env.sh").read_text()
    assert 'export UV_PYTHON="$PYTHON"' in env
    assert "UV_PYTHON_DOWNLOADS=never" in env
    assert "--system-site-packages" in env


@pytest.mark.parametrize("script", sorted(p.name for p in DEPLOY.glob("*.sh")))
def test_shell_scripts_parse_and_are_executable(script):
    path = DEPLOY / script
    subprocess.run(["bash", "-n", str(path)], check=True)
    assert path.stat().st_mode & 0o111


def test_service_starts_the_environment_python_directly():
    unit = (DEPLOY / "klex.service").read_text()
    assert "ExecStart=@DIR@/.venv/bin/python -m klex.api" in unit
    assert "Environment=KLEX_HW=real" in unit
    for name in ("klex.service", "klex-backup.service", "klex-backup.timer"):
        assert "uv " not in (DEPLOY / name).read_text()


def test_backup_covers_everything_in_the_data_directory():
    backup = (DEPLOY / "backup.sh").read_text()
    items = re.search(r"^for item in (.+); do$", backup, flags=re.MULTILINE).group(1).split()
    assert {"models", "exports", "protokoll", "klex.toml", "referenzkarte.json"} <= set(items)
    assert "klex.sqlite3" in backup


def test_device_guides_never_start_programs_with_uv_run():
    # On the Pi programs start with .venv/bin/python (no internet there).
    for name in DEVICE_GUIDES:
        text = (ROOT / "docs" / name).read_text()
        for line in text.splitlines():
            if "uv run" in line:
                assert "Nicht `uv run`" in line or "Entwicklungsrechner" in line, (name, line)
