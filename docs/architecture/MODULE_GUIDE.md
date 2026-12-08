# Module Guide (PLANNED)

A "module" is a Django app. Each owns its tables, pages and business rules.

## Planned modules
| App | Owns | Depends on |
|---|---|---|
| `accounts` | custom `User` (role, branch), role-permission mixin | branches |
| `branches` | `Branch` | - |
| `inventory` | Category, Product, Stock, StockMovement, adjustments | branches |
| `purchasing` | Supplier, Purchase, SupplierPayment | inventory |
| `transfers` | StockTransfer and items | inventory |
| `customers` | Customer | branches |
| `sales` | Sale, SaleItem, invoice numbers, receipts | inventory, customers, payments |
| `payments` | Payment, PaymentAllocation, LedgerEntry | customers, branches |
| `returns` | SaleReturn and exchanges | sales, inventory, payments |
| `expenses` | ExpenseCategory, Expense, CashClosing | branches |
| `reports` | Read-only reports; no tables | all of the above |
| `audit` | AuditLog | accounts |
| `dashboard` (optional) | The home page | any |

`accounts` and `branches` reference each other (user -> branch); keep the dependency one-way in code: `accounts` may import `branches`, never the reverse.

## Layout of each app
```
<app>/
  models.py     # tables + simple rules about one record
  services.py   # business actions that touch several tables
  views.py      # thin: permission check, call a service, render
  forms.py      # input validation
  urls.py
  admin.py
  tests/        # models, services, views
```
Project-level folders: `config/` (settings, root URLs), `templates/`, `static/`, `docs/`.

## Dependency rules
1. Foundation modules never import business modules.
2. Dependencies point only "downward" (see `ARCHITECTURE.md`); if two modules need each other, move the shared part lower.
3. `reports` only reads.
4. Other modules write audit entries through one function in `audit`, not by creating rows by hand.

## Checklist for a new module
1. `python manage.py startapp <name>`; add to `INSTALLED_APPS`.
2. Models with `branch` foreign keys where data belongs to a branch.
3. `makemigrations`, read the migration, then `migrate`.
4. Services and tests **before** pages.
5. Views with explicit allowed roles and branch filtering.
6. Add to the menu for the right roles.
7. Update `DATABASE_DESIGN.md`, this file, `PERMISSIONS.md`, `CHANGELOG.md`.
