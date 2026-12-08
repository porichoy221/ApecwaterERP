#!/bin/sh
# Daily database backup for the APEC Water ERP.
#
# What it does:
#   1. Dumps the whole PostgreSQL database into one file (pg_dump custom format).
#   2. Checks the file can be read back (pg_restore --list); a broken file fails.
#   3. Optionally copies it off the server (BACKUP_REMOTE, using rclone).
#   4. Deletes backups older than BACKUP_KEEP_DAYS days.
# Exits with an error (non-zero) if any step fails, so systemd marks the run failed.
#
# Settings come from environment variables (the same file the app uses):
#   DB_NAME, DB_USER, DB_PASSWORD, DB_HOST (default localhost), DB_PORT (default 5432)
#   BACKUP_DIR        folder for backup files (default /var/backups/apec-erp)
#   BACKUP_KEEP_DAYS  how many days to keep (default 30)
#   BACKUP_REMOTE     optional rclone destination, e.g. gdrive:apec-erp-backups
set -eu

: "${DB_NAME:?DB_NAME is not set}"
: "${DB_USER:?DB_USER is not set}"
: "${DB_PASSWORD:?DB_PASSWORD is not set}"
DB_HOST="${DB_HOST:-localhost}"
DB_PORT="${DB_PORT:-5432}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/apec-erp}"
BACKUP_KEEP_DAYS="${BACKUP_KEEP_DAYS:-30}"
export PGPASSWORD="$DB_PASSWORD"

umask 077                      # backup files readable by this user only
mkdir -p "$BACKUP_DIR"
file="$BACKUP_DIR/${DB_NAME}_$(date +%Y-%m-%d_%H%M%S).dump"

echo "Backing up database $DB_NAME to $file"
pg_dump --format=custom --no-owner --no-privileges \
    -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" -f "$file.part"
pg_restore --list "$file.part" > /dev/null    # the file must be readable
mv "$file.part" "$file"
echo "Backup written: $(du -h "$file" | cut -f1)"

if [ -n "${BACKUP_REMOTE:-}" ]; then
    echo "Copying to $BACKUP_REMOTE"
    rclone copy "$file" "$BACKUP_REMOTE"
fi

# Remove local backups older than the retention period (never the newest one).
find "$BACKUP_DIR" -name "${DB_NAME}_*.dump" -type f -mtime +"$BACKUP_KEEP_DAYS" \
    ! -path "$file" -delete
echo "Done."
