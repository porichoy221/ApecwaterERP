# Module Guide

Status: `accounts`, `branches`, `dashboard`, `inventory`, `purchasing` and `transfers` are IMPLEMENTED; the rest are PLANNED.

A "module" is a Django app. Each owns its tables, pages and business rules.

## Planned modules
| App | Owns | Depends on |
|---|---|---|
| `accounts` | custom `User` (role, branch, role groups), `RoleRequiredMixin`, `seed_demo` command | branches |
| `branches` | `Branch`, `visible_to(user)`, branch list page | - (views use `accounts.permissions`, see D-15) |
| `inventory` | Category, Product, Stock, StockMovement; `services.change_stock()` (the only way to change stock), `enter_opening_stock()`, `adjust_stock()`; `seed_demo_inventory` command | branches, accounts (User for `created_by` and role groups) |
| `purchasing` | Supplier, Purchase, PurchaseItem, SupplierPayment, reversals, SupplierLedgerEntry, `PaymentMethod` choices; `services.create_purchase()`, `pay_supplier()`, `reverse_purchase()`, `reverse_supplier_payment()`, `supplier_balance()`; `seed_demo_purchasing` | inventory, branches, accounts |
| `transfers` | StockTransfer, StockTransferItem; `services.send_transfer()`, `receive_transfer()`, `reject_transfer()`, `cancel_transfer()` | inventory, branches, accounts |
| `customers` | Customer | branches |
| `sales` | Sale, SaleItem, invoice numbers, receipts | inventory, customers, payments |
| `payments` | Payment, PaymentAllocation, LedgerEntry | customers, branches |
| `returns` | SaleReturn and exchanges | sales, inventory, payments |
| `expenses` | ExpenseCategory, Expense, CashClosing | branches |
| `reports` | Read-only reports; no tables | all of the above |
| `audit` | AuditLog | accounts |
| `dashboard` | The home page (reads only; no tables) | any |

`accounts` and `branches` reference each other (user -> branch); keep the dependency one-way in models: `accounts` may import `branches`, never the reverse. `branches` views may use `accounts.permissions` (`DECISIONS.md` D-15).

## Layout of each app
```
<app>/
  models.py     # tables + simple rules about one record
  services.py   # business actions that touch several tables
  views.py      # thin: permission check, call a service, render
  forms.py      # input validation
  urls.py
  admin.py
  tests.py      # models, services, views; split into a tests/ folder when it grows
```
Project-level folders: `config/` (settings, root URLs), `templates/`, `tailwind/` (CSS source), `static/` (built CSS), `docs/`.

Later modules that move stock (purchasing, transfers, sales, returns) **must** call `inventory.services.change_stock()` inside their own `transaction.atomic()`; they never touch `Stock` directly.

## Dependency rules
1. Foundation models never import business modules.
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
