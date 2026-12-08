# Deployment Guide

**Status (Stage 11, 2026-12-08):** The server files in `deploy/` are IMPLEMENTED and were tested on a test machine (Ubuntu 24.04, PostgreSQL 16, Nginx, Gunicorn 27): with `DEBUG` off, Nginx served the login page through Gunicorn and served the CSS itself, and `check --deploy` showed only W005 and W021. **Not yet done on a real server:** the hosting provider, domain, HTTPS certificate and off-server backup place are PENDING CONFIRMATION from the owner. Update this guide after the first real deployment.

## Files in `deploy/` (IMPLEMENTED)
| File | What it is |
|---|---|
| `env.example` | The server's settings file. Copy to `/etc/apec-erp/env`, fill in, `chmod 600`. Read by the app, the backup and the drill. |
| `apec-erp.service` | systemd service that runs Gunicorn (3 workers on 127.0.0.1:8000) and restarts it if it stops. |
| `nginx-apec-erp.conf` | Nginx site: serves `/static/` itself and passes everything else to Gunicorn, with the visitor's real IP (X-Real-IP). |
| `backup_db.sh` | One database backup (see `../security/BACKUP_AND_RECOVERY.md`). |
| `apec-erp-backup.service` + `.timer` | Run `backup_db.sh` every day at 02:00 Bangladesh time. |
| `restore_db.sh` | Restore a backup into a new database (refuses an existing one). |
| `restore_drill.sh` | Back up, restore into a temporary database, compare, print PASSED or FAILED. |

Folders assumed (change them in the files if you choose others): code in `/srv/apec-erp/app`, virtual environment in `/srv/apec-erp/venv`, static files in `/srv/apec-erp/staticfiles`, backups in `/var/backups/apec-erp`, all owned by a Linux user `apec`.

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
| `DJANGO_BEHIND_PROXY` | yes behind Nginx | `1`: take the visitor IP for the audit log from Nginx's `X-Real-IP`. Leave `0` without Nginx, or IPs could be faked. |
| `BACKUP_DIR`, `BACKUP_KEEP_DAYS`, `BACKUP_REMOTE` | no | backup folder (default `/var/backups/apec-erp`), days kept (default 30), optional rclone destination for the off-server copy |

Keep them in a file readable only by the application user (for example loaded by the service manager); never in git.

## Steps (Ubuntu 24.04 server; steps 1 to 4 and 9 have not been run on a real server yet)
1. Create the server, then a firewall that allows only SSH and web: `sudo ufw allow OpenSSH && sudo ufw allow 'Nginx Full' && sudo ufw enable`.
2. Install the programs: `sudo apt install python3-venv postgresql nginx certbot python3-certbot-nginx`. Add `rclone` if backups are copied off the server.
3. Create the Linux user and the database (the database user needs CREATEDB for the restore drill):
   ```
   sudo adduser --system --group --home /srv/apec-erp apec
   sudo -u postgres createuser --createdb --pwprompt apec
   sudo -u postgres createdb --owner apec apec_erp
   ```
4. Get the code and install it, as user `apec`:
   ```
   git clone <repository> /srv/apec-erp/app
   python3 -m venv /srv/apec-erp/venv
   /srv/apec-erp/venv/bin/pip install -r /srv/apec-erp/app/requirements.txt
   ```
5. Settings: `sudo mkdir /etc/apec-erp`, copy `deploy/env.example` to `/etc/apec-erp/env`, fill it in, `sudo chown root:apec /etc/apec-erp/env && sudo chmod 640 /etc/apec-erp/env`.
6. Prepare the database and files. Load the settings first with `set -a; . /etc/apec-erp/env; set +a`:
   ```
   python manage.py migrate
   python manage.py collectstatic --noinput
   python manage.py check --deploy
   python manage.py createsuperuser
   ```
   `check --deploy` should show only W005 and W021 (HSTS subdomains/preload). Those two are deliberate until the domain and its subdomains are known. The first user is created with role Owner. Never load demo data here: `seed_demo` refuses when `DEBUG` is off.
7. Start the app: copy `deploy/apec-erp.service` to `/etc/systemd/system/`, then `sudo systemctl daemon-reload && sudo systemctl enable --now apec-erp`.
8. Nginx: install `deploy/nginx-apec-erp.conf` as shown at the top of that file, with the real domain.
9. HTTPS: point the domain's DNS to the server, then `sudo certbot --nginx -d <domain>`. Certbot renews the certificate by itself.
10. Backups: install the backup service and timer (top of `deploy/apec-erp-backup.timer`). Then run `deploy/restore_drill.sh` once and record the result (`../security/BACKUP_AND_RECOVERY.md`).
11. Log in as Owner from another computer and complete a test sale on a test branch.

## Updating a live system
1. Take a backup: `sudo systemctl start apec-erp-backup`.
2. Pull the new code.
3. `pip install -r requirements.txt`; `python manage.py migrate`; `python manage.py collectstatic`.
4. Restart Gunicorn: `sudo systemctl restart apec-erp`.
5. Smoke test: log in, open dashboard, create and reverse a test record.
6. If it fails: restore the previous code; if the migration changed the database, restore the backup from step 1.

## Rollback note
Migrations that remove or change data cannot always be reversed. That is why step 1 is not optional.
