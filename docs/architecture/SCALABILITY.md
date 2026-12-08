# Scalability: how to grow without rewriting

Nothing in this file is built. It records the habits the code must follow **from the first line** so that growth later is a configuration change, not a rewrite.

## Habits to keep from day one
| Habit | Why it makes growth easy | Status |
|---|---|---|
| All configuration from environment variables | Moving servers = new environment, same code | PLANNED |
| No absolute paths or IPs in code | Code runs anywhere | PLANNED |
| Stateless application (no data kept in server memory or local files) | Any number of identical servers can run it | PLANNED |
| Sessions in the database (Django default) | Shared across servers automatically | PLANNED (Django default; keep it) |
| Files only through Django's storage settings (`STORAGES`) | Switch to object storage by config | PLANNED; no file uploads in the MVP |
| Migrations in version control | Same schema everywhere | PLANNED |
| Backups independent of the application server | Server loss is not data loss | PLANNED |

## Growth path
| Need | Action | Code change |
|---|---|---|
| Disk full | Enlarge the disk or attach a volume; move backups elsewhere | None |
| Slow because of CPU/RAM | Resize the server; raise Gunicorn worker count | None |
| Move to another server | Install the app, set environment variables, restore the latest PostgreSQL backup, update DNS | None |
| Database competing with the app | Put PostgreSQL on its own server; change `DB_HOST` | None, if the code reads the database only from the environment |
| Uploaded files grow | Configure Django `STORAGES` to point at object storage | Settings only |
| More users than one server handles | Run several app servers behind a load balancer, all using the same database and storage | None, thanks to stateless design; run `migrate` from one server only |
| Reports get slow | Add database indexes first; then summary tables or read-only replica | Targeted, only after measuring |

## Do not do yet
Microservices, Kubernetes, caching layers, task queues. If one is ever needed (for example, SMS sending in the background), add that single piece, not a platform.

## Things that quietly break scaling (watch in code review)
- Saving files to a local folder with a hardcoded path.
- Module-level variables that store user or business data.
- Settings that contain a server name or password.
- Business logic inside templates or views (cannot be reused when an API or mobile app is added).
