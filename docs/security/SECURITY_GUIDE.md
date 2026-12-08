# Security Guide (PLANNED)

## Use Django's protections (do not switch them off)
Password hashing and validators, CSRF tokens in every form, clickjacking and security middleware, template auto-escaping, POST-only logout.

## Settings to get right before deployment
Running `DJANGO_DEBUG=0 python manage.py check --deploy` on a default Django project reports these (seen in the discarded prototype); fix all of them:
| Warning | Meaning | Fix |
|---|---|---|
| W004 | No HSTS | `SECURE_HSTS_SECONDS` once HTTPS works |
| W008 | No HTTP-to-HTTPS redirect | `SECURE_SSL_REDIRECT = True` |
| W009 | Weak secret key | Long random `DJANGO_SECRET_KEY` |
| W012 | Session cookie not secure-only | `SESSION_COOKIE_SECURE = True` |
| W016 | CSRF cookie not secure-only | `CSRF_COOKIE_SECURE = True` |

## Design rules
- `DJANGO_DEBUG` must default to **off**, and a missing `DJANGO_SECRET_KEY` must stop the app in production. Do not ship a development fallback.
- Consider protection against repeated password guessing (lockout or rate limit) and two-factor login for the Owner.
- Move `/admin/` to a non-default address or restrict it.
- Demo or seed data and shared demo passwords are development-only; never load them in production. (`seed_demo` refuses to run when `DEBUG` is off: IMPLEMENTED.)
- Password reset by e-mail needs an e-mail backend configured; do not assume it works.
- Audit log and backups: `AUDIT_LOGGING.md`, `BACKUP_AND_RECOVERY.md`.

## Keeping secrets out of Git
`.gitignore` blocks `.env` files, keys, certificates, database files, backups, dumps and data exports. Before `git add`, run `git status` and check nothing secret is listed; `git check-ignore -v <file>` shows whether a file is ignored. If a secret is ever pushed, change it immediately (deleting the commit is not enough).

## Production checklist
1. `DJANGO_DEBUG=0`, random secret key, exact `DJANGO_ALLOWED_HOSTS`.
2. HTTPS only, with secure cookies and HSTS.
3. `python manage.py check --deploy` shows no warnings.
4. Strong, unique passwords for the Owner and Managers; no demo users.
5. Database user has only the permissions the app needs; the database is not reachable from the internet.
6. Server updates, firewall allowing only web and SSH, SSH by key.
7. Backups running **and restored at least once** as a test.
8. Keep Django and dependencies updated; follow Django security releases.

## Secrets
Server environment only. Never commit them, paste them in chats, or put them in docs. If one leaks, replace it at once (changing `SECRET_KEY` logs everyone out).

## Business-level safeguards
No silent edits or deletes of financial records, reasons for reversals, audit log, role permissions: see `PERMISSIONS.md`, `AUDIT_LOGGING.md`.
