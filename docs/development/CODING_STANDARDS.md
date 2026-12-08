# Coding Standards

Goal: a beginner/intermediate Django developer can read any file and know what it does.

## Patterns already used in Stage 1 (IMPLEMENTED; copy them)
- Small apps with one job (`accounts`, `branches`).
- Class-based views with a mixin for permissions (`RoleRequiredMixin`).
- Database constraints for must-never-break rules (`only_one_head_branch`).
- Choices defined with `models.TextChoices` (`User.Role`).
- Role groups defined once on the model (`User.BRANCH_LIST_ROLES`) and used by both the page and the menu; templates never compare role names.
- Branch filtering as a queryset method (`Branch.objects.visible_to(user)`).
- Docstrings on models and mixins explaining *why*.
- Tests for each rule.

## Standards for all new code (PLANNED conventions)
### Structure
- Models: data and simple rules about one record. Services (`services.py`): actions that change several records. Views: thin. See `../architecture/MODULE_GUIDE.md`.
- No business logic in templates. No SQL in views; use the ORM.
- Keep functions short and single-purpose. Prefer clarity over cleverness.

### Naming
| Thing | Style | Example |
|---|---|---|
| Models | singular, CapWords | `StockTransfer` |
| Functions/variables | snake_case, verbs for actions | `complete_sale()`, `reverse_payment()` |
| URL names | `app_action` | `sales_create` |
| Templates | `templates/<app>/<name>.html` | `templates/sales/list.html` |
| Constants | UPPER_CASE | `DEMO_PASSWORD` |

### Money, stock, dates
- `Decimal` for money; never `float`.
- Never change `Stock` quantity directly; always create a `StockMovement` through one service function.
- Never edit or delete financial rows; use reversals.
- Use `timezone.now()`, not `datetime.now()`.

### Transactions and concurrency
- Wrap multi-table actions in `transaction.atomic()`.
- When checking and reducing stock, lock the row (`select_for_update()`) so two salesmen cannot sell the last unit at the same time. (This works on PostgreSQL; SQLite ignores row locks, so test concurrency on PostgreSQL.)

### Validation and errors
- Validate in forms and again in services. Raise a clear, user-readable error (for example `InsufficientStock`) and show it in the page; do not hide errors with a bare `except`.

### Migrations
- One purpose per migration. Read the generated file before committing.
- Never edit a migration that has run on real data; add a new one.
- Renames and data changes: write explicit steps, test on a copy of real data.

### Git and docs
- Small commits with clear messages. Update `CHANGELOG.md` and the relevant docs in the same change.
- Dependencies: add only when necessary; pin versions in `requirements.txt`.

### Style
Follow PEP 8. Optional tools: `black`, `ruff`. If adopted, record it in `DECISIONS.md`.
