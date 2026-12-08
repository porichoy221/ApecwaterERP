#!/bin/sh
# Restore a backup file into a NEW, empty database.
#
#   deploy/restore_db.sh <backup-file> <new-database-name>
#
# It refuses to touch a database that already exists, so it can never
# overwrite live data by mistake. To bring the restored copy into use, point
# the app at it (DB_NAME) and restart the app. See
# docs/security/BACKUP_AND_RECOVERY.md.
#
# Uses DB_USER, DB_PASSWORD, DB_HOST, DB_PORT from the environment. DB_USER
# needs permission to create databases (CREATEDB), or run it as postgres.
set -eu

if [ $# -ne 2 ]; then
    echo "Usage: $0 <backup-file> <new-database-name>" >&2
    exit 2
fi
backup="$1"
target="$2"
: "${DB_USER:?DB_USER is not set}"
: "${DB_PASSWORD:?DB_PASSWORD is not set}"
DB_HOST="${DB_HOST:-localhost}"
DB_PORT="${DB_PORT:-5432}"
export PGPASSWORD="$DB_PASSWORD"
conn="-h $DB_HOST -p $DB_PORT -U $DB_USER"

[ -f "$backup" ] || { echo "Backup file not found: $backup" >&2; exit 1; }

exists=$(psql $conn -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$target'")
if [ "$exists" = "1" ]; then
    echo "Database $target already exists. Choose a new name; nothing was changed." >&2
    exit 1
fi

echo "Creating database $target"
createdb $conn "$target"
echo "Restoring $backup into $target"
pg_restore --no-owner --no-privileges --exit-on-error $conn -d "$target" "$backup"
echo "Restore finished."
