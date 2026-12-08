# Backup and Recovery

**Status (Stage 11, 2026-12-08):** The backup, restore and restore-drill scripts are IMPLEMENTED in `deploy/` and the drill PASSED on the development database (below). **Not yet running on a real server**, and the off-server backup place is PENDING CONFIRMATION from the owner. A backup that has never been restored is not a backup, so the restore drill is part of the requirement (CONFIRMED REQUIREMENT).

## What must be protected
1. The database (all business data). Most important.
2. Uploaded files, if any are added later (none exist now).
3. The server settings file `/etc/apec-erp/env` (stored securely, separately from the database backup; without it the backup still works, but the secret key and passwords must be set again).
4. The code is in version control, so it is restored from there.

## The plan as built
| Item | Setting |
|---|---|
| Frequency | Daily at 02:00 Bangladesh time (`deploy/apec-erp-backup.timer`); if the server was off, it runs at the next start. Also before every update that changes the database. |
| Method | `pg_dump` custom format, one file per run, named `<database>_<date>_<time>.dump`. Each file is read back with `pg_restore --list` before it is kept. |
| Location | `/var/backups/apec-erp` on the server, readable only by the app user. Plus an off-server copy with `rclone` when `BACKUP_REMOTE` is set (PENDING CONFIRMATION: where). |
| Retention | 30 days on the server (`BACKUP_KEEP_DAYS`), suggested and PENDING CONFIRMATION. The newest file is never deleted. |
| Monitoring | A failed backup marks the systemd job failed: `systemctl status apec-erp-backup` and `journalctl -u apec-erp-backup`. Check weekly that the newest file is from today. Automatic notification is not built (PLANNED, if wanted). |

## Commands
Take a backup now (on the server): `sudo systemctl start apec-erp-backup`

Restore into a NEW database (the script refuses a name that already exists, so live data cannot be overwritten):
```
set -a; . /etc/apec-erp/env; set +a
deploy/restore_db.sh /var/backups/apec-erp/apec_erp_2026-12-08_020000.dump apec_erp_restored
```
To bring the restored copy into use: set `DB_NAME=apec_erp_restored` in `/etc/apec-erp/env` and `sudo systemctl restart apec-erp`.

## Restore drill (before launch, then every quarter, and after changing the backup setup)
Run from the app folder, at a quiet time (nobody entering data), with the settings loaded:
```
set -a; . /etc/apec-erp/env; set +a
deploy/restore_drill.sh
```
It:
1. takes a fresh backup;
2. restores it into a temporary database;
3. compares the "data fingerprint" of the live database and the copy (`python manage.py data_fingerprint`: for every table, the number of rows, the highest id and the total of every money and quantity column);
4. checks that the copy needs no migrations;
5. deletes the temporary database, and prints `RESTORE DRILL PASSED` or `FAILED` with the differences.

A drill fails if even one row or one taka is missing. This was checked by deleting one stock movement in a restored copy: the comparison showed the difference.

Once a quarter, also restore the latest **off-server** copy by hand with `restore_db.sh`, point a test copy of the app at it and log in.

Write the date, the backup used, how long it took and the result in the log below and in `../development/CHANGELOG.md`.

### Drill log
| Date | Where | Backup | Result |
|---|---|---|---|
| 2026-12-08 | Development database (test machine, PostgreSQL 16) | `apec_dev_2026-12-08_130533.dump` | PASSED, 33 tables match, 3 seconds |

## Recovery scenarios
| Situation | Action |
|---|---|
| Wrong data entered | Do **not** restore; use a reversal (`AUDIT_LOGGING.md`) |
| Server lost | New server, install app, set environment, restore latest dump, point DNS |
| Database corrupted | Restore latest dump to a new database, switch `DB_NAME`, then investigate |
| Accidental deletion by an admin | Restore into a *separate* database, copy back only the missing rows |

Maximum possible data loss with daily backups is up to one day. If the client cannot accept that, discuss more frequent backups.
