# Infrastructure Architecture

## Development (PLANNED)
Django's `runserver` on a developer machine. Prefer PostgreSQL from the start (see `DECISIONS.md` D-06) so stock-locking and concurrency behave as in production. A development database must never hold real business data.

## Target for launch (PLANNED, not built)
One server running everything, with an independent backup copy.
```mermaid
flowchart LR
    U[Owner / staff browsers over HTTPS] --> N[Nginx: HTTPS, static files]
    N --> G[Gunicorn running Django]
    G --> P[(PostgreSQL)]
    G --> S[Static files]
    P --> B[Daily backup job]
    B --> O[Backup storage on a different machine or provider]
```
| Component | Role | Notes |
|---|---|---|
| Nginx | Receives web traffic, terminates HTTPS, serves static files | Needs a domain name and a certificate |
| Gunicorn | Runs the Django application | |
| PostgreSQL | Production database | Needs the `psycopg` driver |
| Backup job | Daily dump, copied off the server | See `../security/BACKUP_AND_RECOVERY.md` |

Server size is an open decision; this application is small (a few branches, a few users). Choose the provider and size with the client; I do not have current prices.

## Configuration through the environment
**IMPLEMENTED (2026-12-08).** Settings are read by `config/env.py`; the full list with explanations is in `.env.example` at the project root:
`DJANGO_DEBUG`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DB_CONN_MAX_AGE`, `DJANGO_STATIC_ROOT`, `DJANGO_MEDIA_ROOT`, `DJANGO_SECURE_SSL`, `DJANGO_HSTS_SECONDS`.
In development, copy `.env.example` to `.env`. No extra package is needed: `config/env.py` reads the file itself.

Rules: no passwords, IP addresses or server paths in code; secrets are never committed; the production environment file is readable only by the application user.

## What is deliberately not here
No containers, load balancers, caches, queues or separate services. They add failure modes without helping a business of this size. `SCALABILITY.md` explains how to add them later if needed.
