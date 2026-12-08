# Debugging Guide

## First commands (once the project exists)
```
python manage.py check              # configuration problems
python manage.py showmigrations     # which migrations are applied
python manage.py test               # is the logic still correct?
python manage.py shell              # try code and look at data
python manage.py dbshell            # raw database prompt
python manage.py sqlmigrate <app> <number>   # SQL a migration will run
```

## Problems to expect (several were met in a discarded Stage 1 prototype)
| Symptom | Likely cause | Fix |
|---|---|---|
| **403 Forbidden** on an Owner/Manager page | User's role is wrong | Check `user.role` in admin or shell |
| Admin account gets 403 though it is "superuser" | Django's `createsuperuser` gave the default role (Salesman) | Fixed since 2026-12-08 (`createsuperuser` now makes an Owner). For an older account, set the role to Owner in admin or shell |
| Manager sees an empty list | Manager has no branch, so the branch filter matches nothing | Assign a branch |
| `no such table` | Migrations not applied | `python manage.py migrate` |
| `IntegrityError` ... `non_owner_must_have_branch` | A Manager/Accountant/Salesman was saved without a branch | Choose a branch, or set role Owner |
| `IntegrityError` on the head-branch constraint | A second branch was marked head | Untick `is_head` on the new branch |
| `ProtectedError` deleting a branch | Users still belong to it (`PROTECT`) | Reassign or deactivate users; prefer `is_active=False` |
| "Method not allowed" on logout | Logout must be POST in Django 5 | Use a form button, not a plain link |
| Page unstyled | With `DEBUG=0` Django does not serve static files | Use `DEBUG=1` in development; configure static files for production |
| 400 `DisallowedHost` | Host not in `DJANGO_ALLOWED_HOSTS` | Add it. In `manage.py shell`, test-client calls need `HTTP_HOST='localhost'` |
| Errors when migrating after changing the user model | `AUTH_USER_MODEL` changed after data existed | Never change it; on a throwaway dev database, recreate it |
| Stock goes negative or mismatches | A code path changed `Stock` without a `StockMovement` | Compare movements against stock; always use the one stock service |

## A method that works
1. **Reproduce** with exact steps and the exact user/role.
2. **Read the error from the bottom up**: the last lines name the problem; the file and line above show where.
3. **Check the data**, not only the code (`shell`).
4. **Isolate** with a small failing test.
5. **Fix, run all tests, keep the test**, add a line to `CHANGELOG.md`.

## Tips
- `DEBUG=1` shows a detailed error page; never leave it on for real users.
- Use temporary `print()` or `logging`; remove prints before committing. Configure Django `LOGGING` to a file for production.
- For money or stock mismatches: ledger lines and stock movements must always add up to the totals. That is why those tables are append-only.
