#!/usr/bin/env bash
# Copies calibrations, models, logs, test protocol entries and settings out of the data directory
# into one dated archive (Q05). Runs daily through klex-backup.timer and can
# be started by hand:
#
#     ./deploy/backup.sh                      into ~/klex-backup
#     ./deploy/backup.sh /media/stick/klex    onto a USB stick
#
# The database is copied with the SQLite backup function, so the copy is
# consistent even while the device software is writing. The newest
# KLEX_BACKUP_KEEP archives (default 30) are kept.
#
# The archives stay on the Pi. To get them into the project folder and to
# GitHub, fetch them with the laptop (docs/installation.md, Datensicherung).

set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA="${KLEX_DATA_DIR:-$DIR/data}"
TARGET="${1:-${KLEX_BACKUP_DIR:-$HOME/klex-backup}}"
KEEP="${KLEX_BACKUP_KEEP:-30}"
STAMP="$(date +%Y-%m-%d_%H%M%S)"
NAME="klex-backup_$STAMP"

if [ ! -d "$DATA" ]; then
    echo "Datenordner $DATA fehlt, nichts zu sichern." >&2
    exit 1
fi

mkdir -p "$TARGET"
WORK="$(mktemp -d)"
# ":?" stops the script instead of deleting from "/" should a name be empty.
trap 'rm -rf -- "${WORK:?}"' EXIT
mkdir -p "$WORK/$NAME"

if [ -f "$DATA/klex.sqlite3" ]; then
    python3 - "$DATA/klex.sqlite3" "$WORK/$NAME/klex.sqlite3" <<'PY'
import sqlite3
import sys

source = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
target = sqlite3.connect(sys.argv[2])
with target:
    source.backup(target)
target.close()
source.close()
PY
fi
for item in models exports protokoll klex.toml referenzkarte.json; do
    if [ -e "$DATA/$item" ]; then
        cp -a "$DATA/$item" "$WORK/$NAME/"
    fi
done
# Messages of the service of the last 30 days, if the journal can be read.
journalctl -u klex --since "-30 days" --no-pager >"$WORK/$NAME/klex-journal.log" 2>/dev/null || true
git -C "$DIR" rev-parse HEAD >"$WORK/$NAME/software-version.txt" 2>/dev/null || true

tar -czf "$TARGET/$NAME.tar.gz" -C "$WORK" "$NAME"
echo "Gesichert: $TARGET/$NAME.tar.gz"

# Remove the oldest archives beyond KEEP.
find "$TARGET" -maxdepth 1 -name 'klex-backup_*.tar.gz' -printf '%f\n' | sort -r \
    | tail -n "+$((KEEP + 1))" | while read -r old; do
        rm -f -- "${TARGET:?}/${old:?}"
    done
