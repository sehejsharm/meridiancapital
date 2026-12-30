#!/usr/bin/env bash
# Nightly backup of the trading database and state.
#
# The SQLite file is the entire trade history, the audit log and every
# algorithm's source, and it lives on one VM with no replica. This keeps a
# rolling set of consistent copies on disk and sends each one off the machine,
# because a backup on the same machine does not survive the failure it exists
# for.
#
# Uses SQLite's own online backup API through Python, not cp: the engine writes
# in WAL mode while this runs, and copying the file by hand can capture a torn
# database. Python rather than the sqlite3 CLI because the CLI is not installed
# by install.sh and may not exist on the VM at all.
#
#   sudo bash backend/deploy/backup.sh
#   sudo bash backend/deploy/backup.sh --remote user@host:/path/   (via scp)
#   sudo bash backend/deploy/backup.sh --hourly    (the market-hours copies: named
#        meridian-hourly-*, kept MERIDIAN_BACKUP_HOURLY_KEEP_HOURS hours, default 48)
#
# Where the copy goes off the machine is read from /etc/meridian/meridian.env,
# so the nightly timer sends it without anyone passing an argument:
#
#   MERIDIAN_BACKUP_REMOTE=user@host:/path/     scp target (root's SSH key)
#   MERIDIAN_BACKUP_URL=https://.../o/          HTTPS upload address ending in "/"
#                                               (an Oracle Object Storage
#                                               pre-authenticated request works)
#   MERIDIAN_BACKUP_PASSPHRASE=...              encrypts every copy, local and off-machine
#
# The database holds every uploaded program's source. With a passphrase every copy
# is encrypted (AES-256, openssl), the one kept on the VM included. Without one the
# local copy stays a plain .gz and NOTHING leaves the machine: an unencrypted
# database is never uploaded or copied off, by HTTPS or by scp.
#
# This runs as root inside a directory the service account can write, so it never
# trusts a name or a link found there: snapshots are made in a root-only scratch
# folder, files are moved into place with rename (which does not follow links),
# the backup folder itself must not be a symlink, and every file argument is
# quoted and passed after `--`.
#
# The outcome is written to <backup dir>/last-backup.json; the dashboard's
# Reliability page reads it, and the API alerts when a night is missed or the
# off-machine copy failed. The address and the passphrase are never written there.
# When no backup could be made, why is written to last-backup-failure.json, and the
# API says it at once: the check of each copy is what notices a database damaged in
# a part nobody has opened since.

set -euo pipefail
umask 077

ENV_FILE="${MERIDIAN_ENV_FILE:-/etc/meridian/meridian.env}"

# One value from the env file, without sourcing it (its values are not shell).
env_value() {
    local key="$1" line
    [[ -r "$ENV_FILE" ]] || return 0
    line="$(grep -m1 -E "^${key}=" -- "$ENV_FILE" || true)"
    line="${line#*=}"
    line="${line%\"}"; line="${line#\"}"
    line="${line%\'}"; line="${line#\'}"
    printf '%s' "$line"
}

setting() {  # the environment wins, then the env file
    local key="$1" val="${!1:-}"
    [[ -n "$val" ]] || val="$(env_value "$key")"
    printf '%s' "$val"
}

DATA_DIR="$(setting MERIDIAN_DATA_DIR)"; DATA_DIR="${DATA_DIR:-/var/lib/meridian}"
DB="${MERIDIAN_DB_PATH:-$DATA_DIR/meridian.db}"
BACKUP_DIR="${MERIDIAN_BACKUP_DIR:-$DATA_DIR/backups}"
KEEP_DAYS="${MERIDIAN_BACKUP_KEEP_DAYS:-30}"
HOURLY_KEEP_HOURS="${MERIDIAN_BACKUP_HOURLY_KEEP_HOURS:-48}"
PREFIX="meridian"
# Compression level: the nightly copy is made after the close and kept 30 days; the hourly ones run while
# the trader does, so they take the fastest level (a year of data: 2.5 s of CPU against 6.5, files 14% larger;
# measured 20 Dec 2026). gunzip reads either.
GZIP_LEVEL=6
REMOTE="$(setting MERIDIAN_BACKUP_REMOTE)"
URL="$(setting MERIDIAN_BACKUP_URL)"
PASSPHRASE="$(setting MERIDIAN_BACKUP_PASSPHRASE)"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --remote) REMOTE="${2:-}"; shift 2 ;;
        --hourly) PREFIX="meridian-hourly"; GZIP_LEVEL=1; shift ;;
        *) echo "unknown argument: $1" >&2; exit 2 ;;
    esac
done

[[ "$KEEP_DAYS" =~ ^[0-9]+$ ]] || { echo "MERIDIAN_BACKUP_KEEP_DAYS must be a number" >&2; exit 2; }
[[ "$HOURLY_KEEP_HOURS" =~ ^[0-9]+$ ]] || { echo "MERIDIAN_BACKUP_HOURLY_KEEP_HOURS must be a number" >&2; exit 2; }

stamp="$(date +%Y%m%d-%H%M%S)"
if [[ -L "$BACKUP_DIR" ]]; then
    echo "refusing: $BACKUP_DIR is a symbolic link" >&2
    exit 1
fi
mkdir -p -- "$BACKUP_DIR"

if [[ ! -f "$DB" ]]; then
    echo "no database at $DB — nothing to back up" >&2
    exit 1
fi

# Root-only scratch space: the plaintext snapshot never sits in the backup folder.
# On the disk, not in /tmp: on a new Ubuntu that is half of the machine's memory (475 MB here), too small for a copy.
work="$(mktemp -d -p "${TMPDIR:-/var/tmp}")"
why="the backup script failed: sudo journalctl -u meridian-backup -u meridian-backup-hourly"
made=""
ended() {
    if [[ $? -ne 0 && -z "$made" ]]; then
        printf '{"ts": "%s", "why": "%s"}\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$why" > "$work/failure" \
            && chmod 644 -- "$work/failure" && mv -fT -- "$work/failure" "$BACKUP_DIR/last-backup-failure.json" || true
    fi
    rm -rf -- "$work"
}
trap ended EXIT
chmod 700 -- "$work"

# Room for it first: the snapshot is as large as the database and its copy may be too, and a copy that filled the
# disk would take the trading program's own files down with it.
size_kb=$(( ($(stat -c %s -- "$DB") + $(stat -c %s -- "$DB-wal" 2>/dev/null || echo 0)) / 1024 ))
need_kb=$(( 2 * size_kb + ${MERIDIAN_BACKUP_SPARE_MB:-1024} * 1024 ))
for folder in "$work" "$BACKUP_DIR"; do
    free_kb="$(df --output=avail -k -- "$folder" | tail -n 1)"
    if (( free_kb < need_kb )); then
        why="there is no room for it: $((free_kb / 1024)) MB free, $((need_kb / 1024)) MB needed"
        echo "NO ROOM FOR A BACKUP: $((free_kb / 1024)) MB free for $folder, $((need_kb / 1024)) MB needed" >&2
        echo "(twice the database, and ${MERIDIAN_BACKUP_SPARE_MB:-1024} MB left for everything else). Nothing was written." >&2
        exit 1
    fi
done

name="$PREFIX-$stamp.db"
snap="$work/$name"

# The system's Python: this runs as root, and the desk's own packages are the service account's to change.
PY_BIN="${MERIDIAN_PYTHON:-$(command -v python3)}"

# Everything large is written through gently.py, a piece at a time, so the trading program and the desk never
# wait behind the backup for the disk. Low priority alone does not do that (it says why, with the figures).
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
gently() { "$PY_BIN" -I "$HERE/gently.py" "$@"; }

# A consistent snapshot of a live, actively-written database, then verified
# before anything old is pruned — an unverified backup is not a backup.
gently snapshot "$DB" "$snap" 2> "$work/said" || {
    cat -- "$work/said" >&2
    if grep -qE "integrity check failed|malformed|not a database" -- "$work/said"; then
        why="THE DATABASE IS DAMAGED (its integrity check failed). Put a backup back: docs/RUNBOOK.md, section 5, one command"
    fi
    exit 1
}

# The engine's crash-recovery files are small and matter on a restore. Globbed,
# never parsed from `ls`; links and names that could read as options are skipped.
state_files=()
shopt -s nullglob
for f in "$DATA_DIR"/gk50k_state*.json "$DATA_DIR"/engine*.pid; do
    base="$(basename -- "$f")"
    [[ -f "$f" && ! -L "$f" && "$base" != -* ]] || continue
    state_files+=("$base")
done
shopt -u nullglob
state="$work/$PREFIX-state-$stamp.tar.gz"
if [[ ${#state_files[@]} -gt 0 ]]; then
    tar -czf "$state" -C "$DATA_DIR" -- "${state_files[@]}" 2>/dev/null || rm -f -- "$state"
fi

compressed() { gzip "-$GZIP_LEVEL" -c -- "$snap"; }

encrypted_stream() {  # stdin to stdout
    MERIDIAN_BACKUP_PASSPHRASE="$PASSPHRASE" openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt \
        -pass env:MERIDIAN_BACKUP_PASSPHRASE
}

off="not set up"      # ok | failed | not set up
target=""
encrypted=false
keep="$work/$name.gz"           # what is kept on the VM, and what is sent

if [[ -n "$PASSPHRASE" ]]; then
    # Compressed and encrypted in one pass (pipefail: any part failing fails it), so the disk is written once.
    if compressed | encrypted_stream | gently write "$work/$name.gz.enc"; then
        keep="$work/$name.gz.enc"
        encrypted=true
        if [[ -f "$state" ]] && encrypted_stream < "$state" > "$state.enc"; then
            rm -f -- "$state"; state="$state.enc"
        fi
    else
        echo "ENCRYPTION FAILED — the backup is kept on this VM unencrypted and not sent off the machine" >&2
        [[ -n "$REMOTE" || -n "$URL" ]] && off="failed"
    fi
fi
[[ "$encrypted" == true ]] || compressed | gently write "$keep"
rm -f -- "$snap"

final="$BACKUP_DIR/$(basename -- "$keep")"
# rename(2) into place: a link planted at the destination is replaced, never followed.
mv -fT -- "$keep" "$final"
if [[ -f "$state" ]]; then
    mv -fT -- "$state" "$BACKUP_DIR/$(basename -- "$state")"
fi
made=1
echo "backup written: $final ($(du -h -- "$final" | cut -f1))$([[ "$encrypted" == true ]] && echo ", encrypted")"

find "$BACKUP_DIR" -maxdepth 1 -type f -name 'meridian-*.gz' -mtime "+$KEEP_DAYS" -delete
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'meridian-*.gz.enc' -mtime "+$KEEP_DAYS" -delete
echo "pruned backups older than $KEEP_DAYS days"
# The market-hours copies only bridge the gap to the next nightly one: kept two days.
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'meridian-hourly-*' -mmin "+$((HOURLY_KEEP_HOURS * 60))" -delete

# ── off the machine ──────────────────────────────────────────────────────────
if [[ "$off" != "failed" && ( -n "$REMOTE" || -n "$URL" ) && "$encrypted" != true ]]; then
    echo "an off-machine copy is set up without MERIDIAN_BACKUP_PASSPHRASE — an unencrypted" >&2
    echo "database is never uploaded or copied off. Set the passphrase; this backup stays on this VM only." >&2
    off="failed"
fi

if [[ "$off" != "failed" && -n "$URL" ]]; then
    target="https"
    case "$URL" in
        https://*) ;;
        *) echo "MERIDIAN_BACKUP_URL must start with https://" >&2; off="failed" ;;
    esac
    if [[ "$off" != "failed" ]]; then
        if curl -fsS --max-time 600 -T "$final" "${URL}$(basename -- "$final")" >/dev/null; then
            off="ok"
            echo "uploaded off-box (encrypted)"
        else
            echo "OFF-BOX UPLOAD FAILED — this backup exists only on this VM" >&2
            off="failed"
        fi
    fi
fi

if [[ "$off" != "failed" && -n "$REMOTE" ]]; then
    target="${target:+$target+}scp"
    if scp -q -o BatchMode=yes -o ConnectTimeout=20 -- "$final" "$REMOTE"; then
        off="ok"
        echo "copied off-box by scp (encrypted)"
    else
        # A failed off-box copy must be loud: the local copy alone does not
        # survive losing the VM, which is the case this exists for.
        echo "OFF-BOX COPY FAILED — this backup exists only on this VM" >&2
        off="failed"
    fi
fi

# What happened, for the dashboard and the API's alert. No address, no passphrase.
# Written in the scratch folder and renamed into place: never through a planted link.
"$PY_BIN" - "$work/last-backup.json" "$(basename -- "$final")" "$final" "$off" "$target" "$encrypted" <<'PYEOF'
import json
import os
import sys
import time

path, name, file, off, target, encrypted = sys.argv[1:7]
with open(path, "w", encoding="utf-8") as fh:
    json.dump({
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "file": name,
        "bytes": os.path.getsize(file),
        "verified": True,
        "off_machine": off,
        "target": target or None,
        "encrypted": encrypted == "true",
    }, fh)
os.chmod(path, 0o644)
PYEOF
mv -fT -- "$work/last-backup.json" "$BACKUP_DIR/last-backup.json"

if [[ "$off" == "failed" ]]; then
    exit 1
fi
if [[ "$off" == "not set up" ]]; then
    echo "note: no off-machine target is set (MERIDIAN_BACKUP_REMOTE or MERIDIAN_BACKUP_URL in $ENV_FILE)."
    echo "      This backup exists only on this VM."
fi
if [[ "$encrypted" != true ]]; then
    echo "note: no MERIDIAN_BACKUP_PASSPHRASE — the copy kept on this VM is not encrypted."
fi
