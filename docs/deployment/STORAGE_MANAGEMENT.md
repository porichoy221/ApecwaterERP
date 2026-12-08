# Storage Management

**Status: PLANNED.** The planned MVP stores only database rows and static files. No uploaded files (`FileField`/`ImageField`) are planned for the MVP.

## What will use disk space
| Item | Growth | Notes |
|---|---|---|
| PostgreSQL database | Grows with every sale, movement, ledger line, audit entry (append-only: it does not shrink) | The main long-term consumer, but text rows are small |
| Backups | Retention count x database size | Keep off the application server |
| Static files | Fixed, small | Rebuilt by `collectstatic` |
| Uploaded files (later, if added: product photos, receipts scans) | Depends | Keep separate from code |
| Logs | Grows daily | Rotate them |

## Monitor
Check free disk space and database size regularly (for example weekly, or by an alert at 80% used). A full disk stops the database and therefore the whole business.

## Rules for developers
- Never write uploaded files to a hardcoded path. Use Django's `MEDIA_ROOT` / `STORAGES` configured through the environment.
- Do not store files in the database.
- Limit upload size and allowed types when uploads are introduced.

## Growth actions
See `../architecture/SCALABILITY.md`: enlarge the disk, move media to object storage by changing the storage setting, move backups to a separate provider.

## Housekeeping
- Rotate logs; delete old backups according to the retention plan.
- Do not delete business records to save space. If the database becomes very large after years, archive with a planned, tested procedure approved by the Owner.
