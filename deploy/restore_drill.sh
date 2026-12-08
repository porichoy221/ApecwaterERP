#!/bin/sh
# Restore drill: proves that today's backup can really be restored.
#
#   deploy/restore_drill.sh
#
# Steps:
#   1. Take a fresh backup with backup_db.sh.
#   2. Restore it into a new temporary database (restore_db.sh).
#   3. Print the data fingerprint (row counts and money totals of every table)
#      of the live database and of the restored copy, and compare them.
#   4. Run Django's migration check against the copy.
#   5. Delete the temporary database. Print PASSED or FAILED.
#
# Run it at a quiet time (no one entering data), because a sale entered
# between steps 1 and 3 would make the two fingerprints differ.
# Run from the project folder with the app's environment loaded.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
project=$(dirname "$here")
PYTHON="${PYTHON:-python}"
: "${DB_NAME:?DB_NAME is not set}"
DB_HOST="${DB_HOST:-localhost}"
DB_PORT="${DB_PORT:-5432}"
: "${DB_USER:?DB_USER is not set}"
export PGPASSWORD="${DB_PASSWORD:?DB_PASSWORD is not set}"
drill_db="${DB_NAME}_restore_drill"
work=$(mktemp -d)
started=$(date +%s)

cleanup() {
    dropdb --if-exists -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" "$drill_db" || true
    rm -rf "$work"
}
trap cleanup EXIT

"$here/backup_db.sh" | tee "$work/backup.log"
backup=$(sed -n 's/^Backing up database .* to //p' "$work/backup.log")

dropdb --if-exists -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" "$drill_db"
"$here/restore_db.sh" "$backup" "$drill_db"

cd "$project"
"$PYTHON" manage.py data_fingerprint > "$work/live.txt"
DB_NAME="$drill_db" "$PYTHON" manage.py data_fingerprint > "$work/restored.txt"
DB_NAME="$drill_db" "$PYTHON" manage.py migrate --check > /dev/null

seconds=$(( $(date +%s) - started ))
if diff -u "$work/live.txt" "$work/restored.txt"; then
    echo "RESTORE DRILL PASSED: $(wc -l < "$work/live.txt") tables match. Backup: $backup. Took ${seconds}s."
else
    echo "RESTORE DRILL FAILED: the restored copy differs from the live database (see above)." >&2
    exit 1
fi
