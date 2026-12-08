# Module Guide

Status: `accounts`, `branches`, `dashboard`, `inventory`, `purchasing`, `transfers`, `customers` `sales` (including returns, Stage 7) `expenses` (Stage 8), `reports` (Stage 9) and `audit` (Stage 10) are IMPLEMENTED. Server files and backup scripts are in `deploy/` (not an app, Stage 11).

A "module" is a Django app. Each owns its tables, pages and business rules.

## Planned modules
| App | Owns | Depends on |
|---|---|---|
| `accounts` | custom `User` (role, branch, role groups), `RoleRequiredMixin`, `seed_demo` command | branches |
| `branches` | `Branch`, `visible_to(user)`, branch list page | - (views use `accounts.permissions`, see D-15) |
| `inventory` | Category, Product, Stock, StockMovement; `services.change_stock()` (the only way to change stock), `enter_opening_stock()`, `adjust_stock()`; `seed_demo_inventory` command | branches, accounts (User for `created_by` and role groups) |
| `purchasing` | Supplier, Purchase, PurchaseItem, SupplierPayment, reversals, SupplierLedgerEntry, `PaymentMethod` choices; `services.create_purchase()`, `pay_supplier()`, `reverse_purchase()`, `reverse_supplier_payment()`, `supplier_balance()`; `seed_demo_purchasing` | inventory, branches, accounts |
| `transfers` | StockTransfer, StockTransferItem; `services.send_transfer()`, `receive_transfer()`, `reject_transfer()`, `cancel_transfer()` | inventory, branches, accounts |
| `customers` | Customer (shared, phone normalised), list/forms, `seed_demo_customers` | - |
| `sales` | Sale, SaleItem, InvoiceCounter, CustomerPayment, PaymentAllocation, CustomerLedgerEntry; `services.create_sale()`, `receive_payment()`, `customer_balance()`, `latest_purchase_cost()`; customer account page; printable receipts, customer and office copy (`SaleReceiptView`, `templates/sales/receipt.html`) and due-payment receipts (`PaymentReceiptView`, `templates/sales/payment_receipt.html`), Stage 6, D-24. Returns and exchanges: SaleReturn, SaleReturnItem; `services.create_return()`, `approve_return()`, `reject_return()`, `item_net_values()`; return pages and receipt (Stage 7, D-25). (Planned `payments` and `returns` apps merged in here, D-23, D-25.) | inventory, customers, purchasing (cost), branches, accounts, common |
| `expenses` | ExpenseCategory, Employee, Expense, ExpenseReversal, CashClosing; `services.create_expense()`, `reverse_expense()`, `close_cash()`, `cash_preview()` (D-26) | branches, accounts, common, sales and purchasing (cash read for closing) |
| `reports` | Read-only reports, no tables: `services.sales_report()`, `money_received()`, `expenses_by_category()`, `profit_report()`; sales and profit pages (D-27); `data_fingerprint` command for the restore drill (Stage 11) | sales, expenses, branches, accounts |
| `audit` | AuditLog (append-only); `services.record()` (the only writer); login signals; audit log page (Stage 10, D-28) | accounts, branches |
| `dashboard` | The home page with today's KPI cards and recent sales, the top-bar search (`/search/`: invoices, customers, products), and the `ui` template tags (icons, menu, status chips, `money`). Reads only; no tables | sales, reports, transfers, inventory, customers |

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
Project-level folders: `config/` (settings, root URLs), `common/` (shared choices such as `PaymentMethod`; not an app), `templates/`, `tailwind/` (CSS source), `static/` (built CSS), `docs/`.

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
