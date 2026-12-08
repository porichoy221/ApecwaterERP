# CLAUDE.md - Instructions for working on the APEC Water ERP

Read this file first, every session. It tells you how to work on this project.

## What this project is
A web-based, multi-branch ERP for APEC Water Technology (water purification business, Bangladesh). Python + Django, PostgreSQL in production, Django Templates and Tailwind CSS (DECIDED, not yet added; see `docs/development/DECISIONS.md` D-10). Modular monolith.

## Reading order
1. `docs/project/PROJECT_OVERVIEW.md` - scope and status labels
2. `docs/project/DEVELOPMENT_ROADMAP.md` - which stage we are on
3. `docs/project/BUSINESS_RULES.md` - how money, stock and dues must behave
4. `docs/architecture/DATABASE_DESIGN.md` and `MODULE_GUIDE.md` - tables and code layout
5. `docs/security/PERMISSIONS.md` - who may do what
6. Other docs as the task needs (`docs/development/CODING_STANDARDS.md` before writing code)

## Honesty rules
- Status labels: IMPLEMENTED (exists and verified), PLANNED, CONFIRMED REQUIREMENT, PENDING CONFIRMATION, DECIDED.
- **Never mark something IMPLEMENTED unless you have run it.** Never say tests passed unless you actually ran them and saw the result.
- Do not invent fields, endpoints or features. If the docs and the code disagree, say so and ask which is right.
- Items marked PENDING CONFIRMATION (VAT, cost method, discounts, payment allocation order, exchange refunds, manager multi-branch, launch date, ...) are **not yours to decide**: ask the owner, or build the simplest option and flag it clearly.

## How to work (the owner is learning while building)
- Build **one stage at a time** from `DEVELOPMENT_ROADMAP.md`, then **stop and show the result** before the next stage.
- Before and while doing each step, explain in simple words **what it is and why we are doing it**. Do not dump code without explanation.
- Double-check code and answers for accuracy before giving them.
- After each stage: run the tests, update `docs/development/CHANGELOG.md`, update the status labels in the docs you touched, and update `DATABASE_DESIGN.md` and `MODULE_GUIDE.md` if models or apps changed.
- Reply in English.

## Non-negotiable technical rules
1. **Money** is `Decimal` (`DecimalField(max_digits=12, decimal_places=2)`), never `float`.
2. **Stock** changes only through one service function that writes a `StockMovement`; never edit `Stock` directly. Stock must never go negative (database CHECK + service validation).
3. **Branch data has a `branch`**, and every non-owner query is filtered by the user's branch through one reusable queryset method (example: `Branch.objects.visible_to(user)`). Shared master data (products, categories, customers, suppliers) has no branch.
4. **Financial records (sales, payments, ledger lines, stock movements, expenses) are never edited or deleted.** Corrections are reversals with a mandatory reason, authorised by Owner or Manager, and are audited.
5. **Multi-table actions** run in `transaction.atomic()`; lock stock rows with `select_for_update()` when checking and reducing stock.
6. **Customer balance** = sum of ledger lines per (customer, branch). One shared customer record; due is separate per branch; an old due is payable only at its own branch.
7. **Transfers** are not sales. The receiving branch must confirm before stock becomes available.
8. **Configuration** comes from environment variables. No hardcoded paths, IPs, passwords or secret keys. Production must refuse to start without them.
9. Set `AUTH_USER_MODEL` before the first migration. Never edit a migration that has run on real data.
10. Use `on_delete=PROTECT` for foreign keys to financial data; deactivate instead of deleting.
11. Every view declares its allowed roles; every sensitive action checks permission in the service too.

## Code style
Simple, readable code for a beginner/intermediate Django developer. Small functions with clear names. Business logic in `services.py`, thin views, no logic in templates. Validate in forms and in services. Tests for every business rule (`docs/development/TESTING_GUIDE.md`).

## Do not
- Do not add microservices, queues, caches or containers.
- Do not add packages unless necessary; explain why when you do.
- Do not run demo or seed data on a production database.
- Do not rewrite or delete existing files without being asked.
- Do not start the next stage without the owner's go-ahead.

## Commands (once the project exists)
```
python manage.py check
python manage.py makemigrations && python manage.py migrate
python manage.py test
python manage.py runserver
```
