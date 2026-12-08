# Backup and Recovery

**Status: PLANNED. Nothing is automated yet.** A development database file is not a backup. A backup that has never been restored is not a backup, so the restore test is part of the requirement (CONFIRMED REQUIREMENT).

## What must be protected
1. The database (all business data). Most important.
2. Uploaded files, if any are added later (none exist now).
3. The environment/configuration file (stored securely, separately from the database backup).
4. The code is in version control, so it is restored from there.

## Plan
| Item | Proposal (PENDING CONFIRMATION of retention with client) |
|---|---|
| Frequency | Daily, at a quiet hour; before every deployment that changes the database |
| Method | PostgreSQL dump in custom format |
| Location | A different machine or provider than the application server (copy automatically) |
| Retention | For example 7 daily, 4 weekly, 12 monthly |
| Protection | Encrypted copy; access limited to the Owner and the maintainer |
| Monitoring | A failed backup must notify someone; check the newest file's date and size weekly |

## Commands (for PostgreSQL; adjust names; not yet run in this project)
Backup:
```
pg_dump -Fc -h "$DB_HOST" -U "$DB_USER" "$DB_NAME" > apec_$(date +%F).dump
```
Restore into an empty database:
```
createdb -h "$DB_HOST" -U "$DB_USER" apec_restore_test
pg_restore --no-owner -h "$DB_HOST" -U "$DB_USER" -d apec_restore_test apec_2026-12-08.dump
```
During development with SQLite, a safe copy is:
```
sqlite3 db.sqlite3 ".backup 'backup.sqlite3'"
```
(Do not copy the file with a plain `cp` while the app is writing.)

## Restore drill (do this before launch, then every quarter)
1. Take the latest backup from the *off-server* location (not from the server itself).
2. Restore it into a separate test database.
3. Point a test copy of the app at it (`DB_NAME` environment variable) and log in.
4. Check: last sale exists, customer balances match the last report, stock totals match.
5. Write the date, the backup used, how long it took, and the result in `../development/CHANGELOG.md`.

## Recovery scenarios
| Situation | Action |
|---|---|
| Wrong data entered | Do **not** restore; use a reversal (`AUDIT_LOGGING.md`) |
| Server lost | New server, install app, set environment, restore latest dump, point DNS |
| Database corrupted | Restore latest dump to a new database, switch `DB_NAME`, then investigate |
| Accidental deletion by an admin | Restore into a *separate* database, copy back only the missing rows |

Maximum possible data loss with daily backups is up to one day. If the client cannot accept that, discuss more frequent backups.
