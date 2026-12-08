# Deployment Guide

**Status: PLANNED and untested.** Nothing here has been run on a server. Treat it as a checklist to follow and correct, not as proven steps. Update it after the first real deployment.

## What the project must contain before it can be deployed
1. Database settings read from environment variables (PostgreSQL).
2. PostgreSQL driver (`psycopg`) and a production web server (`gunicorn`) in `requirements.txt`.
3. `STATIC_ROOT` and a plan to serve static files (Nginx directly, or a package such as WhiteNoise).
4. Secure settings from `../security/SECURITY_GUIDE.md` (HTTPS redirect, secure cookies, HSTS).
5. A safe default: a missing `DJANGO_SECRET_KEY` must stop the app in production.

## Environment variables (IMPLEMENTED in `config/settings.py`; full list in `.env.example`)
| Variable | Required | Example / note |
|---|---|---|
| `DJANGO_SECRET_KEY` | yes | long random value; the app will not start without it |
| `DJANGO_DEBUG` | no | leave unset or `0` in production (default is off) |
| `DJANGO_ALLOWED_HOSTS` | yes in production | `erp.example.com` (comma separated) |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | yes in production | `https://erp.example.com` |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD` | yes | PostgreSQL connection |
| `DB_HOST`, `DB_PORT` | no | default `localhost`, `5432` |
| `DJANGO_STATIC_ROOT`, `DJANGO_MEDIA_ROOT` | no | folders for collected static files and uploads |
| `DJANGO_SECURE_SSL` | no | default `1` (HTTPS redirect and secure cookies when DEBUG is off) |
| `DJANGO_HSTS_SECONDS` | no | default `3600`; raise to `31536000` once HTTPS is stable |

Keep them in a file readable only by the application user (for example loaded by the service manager); never in git.

## Steps (typical Linux server)
1. Create the server, a non-root user, a firewall (allow web and SSH only).
2. Install Python, PostgreSQL, Nginx. Create the database and a limited database user.
3. Copy the code (from version control) to the server; create a virtual environment; `pip install -r requirements.txt`.
4. Set the environment variables.
5. `python manage.py migrate`
6. `python manage.py collectstatic` (after `STATIC_ROOT` exists)
7. Create the first user: `python manage.py createsuperuser`. It is created with role Owner automatically. Never load demo data on a production database (`seed_demo` refuses to run when `DEBUG` is off).
8. Run Gunicorn as a service, for example: `gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 3`
9. Configure Nginx to proxy to Gunicorn and serve static files; enable HTTPS with a certificate.
10. `python manage.py check --deploy` (with the production variables) shows no warnings except W005 and W021 (HSTS subdomains/preload). Those two are deliberate until the domain and its subdomains are known.
11. Set up daily backups and perform a restore test (`../security/BACKUP_AND_RECOVERY.md`).
12. Log in as Owner remotely and complete a test sale on a test branch.

## Updating a live system
1. Take a backup.
2. Pull the new code.
3. `pip install -r requirements.txt`; `python manage.py migrate`; `python manage.py collectstatic`.
4. Restart Gunicorn.
5. Smoke test: log in, open dashboard, create and reverse a test record.
6. If it fails: restore the previous code; if the migration changed the database, restore the backup from step 1.

## Rollback note
Migrations that remove or change data cannot always be reversed. That is why step 1 is not optional.
