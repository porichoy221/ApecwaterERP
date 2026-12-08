# Changelog

Newest first. Add an entry with every change.

## 2026-12-08 - Change a transfer's status later (owner request, D-33)
- **"Change status"** on each transfer and in the transfer list. A transfer in transit can be received, rejected or cancelled. An Owner or Manager can put a decided transfer back in transit, or change it to another status, with a reason. The stock moves back first.
- **History on every transfer:** a new append-only `TransferStatusChange` table (migration `transfers/0002`), also in the audit log (`transfer.reopened`).
- Refused if the goods are no longer there.
- 8 new tests (308 in total) pass on PostgreSQL 16.

## 2026-12-08 - Returns and exchanges made easy to enter (owner request, D-32)
- **Returns page:** a "New return / exchange" button. Find the invoice by number, phone or name.
- **Return page:** choose Exchange, Money back or Credit. An exchange opens the new-sale page for the same customer, and the returned value pays for the new items. A salesman's exchange gets a "Make exchange sale" button after approval.
- A walk-in customer can be added on the return page for an exchange or credit.
- **Migration:** `sales/0004_exchange` (`SaleReturn.is_exchange` + CHECK).
- 5 new tests (300 in total) pass on PostgreSQL 16.

## 2026-12-08 - Add customers and suppliers while selling and buying (owner request, D-31)
- **Sale page:** customer phone, name and email (optional). A new phone adds the customer when the sale is saved. It shows "Existing customer" or "New customer" while you type.
- **Purchase page:** choose a supplier or type a new one (name, phone, email). It is added when the purchase is saved.
- A failed sale or purchase adds nothing. New customers and suppliers are audited.
- **Migrations:** `customers/0002_email`, `purchasing/0002_email` (optional email on customers and suppliers, also on their edit forms).
- 9 new tests (295 in total) pass on PostgreSQL 16.

## 2026-12-08 - New look, dashboard, search and Print buttons (owner request, D-30)
- **New layout from the owner's UI reference:** sidebar with icons (collapsible, phone drawer), top bar with search, branch label and user menu. Also: Inter font, cards, status chips with icons, and tables with a hover row. Files: `templates/base.html`, `tailwind/input.css`, `static/js/shell.js`, `static/icons/`, `static/fonts/`.
- **Dashboard:** KPI cards for today's sales, money received, customer dues and transfers to receive, plus recent sales with Paid/Partial/Due chips.
- **Search** in the top bar (`/search/`, Ctrl K): invoices, customers and products.
- **Print** on reports, sales (including "Print all"), returns, expenses, customer invoices and the audit log. The menu and buttons are left off paper.
- The sales list and customer page show a Paid/Partial/Due status.
- No new packages and no database changes.
- 13 new tests (286 in total) pass on PostgreSQL 16.

## 2026-12-08 - Stage 11: server files, daily backups and restore drill
- **New folder `deploy/`** (D-29). Nothing new is added to the database.
  - `apec-erp.service`: runs the app with Gunicorn under systemd.
  - `nginx-apec-erp.conf`: the Nginx site, which also serves the static files.
  - `env.example`: the server settings file.
  - `backup_db.sh` with `apec-erp-backup.service`/`.timer`: one backup a day at 02:00 Bangladesh time. Each file is checked by reading it back. 30 days are kept. An optional off-server copy goes through rclone.
  - `restore_db.sh`: restores a backup into a new database and refuses an existing one.
  - `restore_drill.sh`: backup, restore and compare.
- **New command `python manage.py data_fingerprint`** (in `reports`): rows, highest id and column totals for every table, used by the drill.
- **New package `gunicorn==27.0.1`:** the production web server. Django's `runserver` must not face the internet.
- **New setting `DJANGO_BEHIND_PROXY`:** behind Nginx, the audit log stores the visitor's real IP (from `X-Real-IP`) instead of 127.0.0.1.
- **Restore drill on the development database:** PASSED (33 tables match, 3 seconds). A copy with one row deleted was caught.
- **Production-mode check on a test machine:** with `DEBUG` off, Nginx and Gunicorn served the login page and the CSS. `check --deploy` showed only W005 and W021.
- **Not done yet:** a real server, domain, HTTPS and off-server copy. They wait for the owner's hosting details.
- 3 new tests (273 in total) pass on PostgreSQL 16.

## 2026-12-08 - Stage 10: audit log and reversals
- **New app `audit`** (migration `audit/0001`, D-28): an append-only `AuditLog`, written only through `audit.services.record()` inside each action's transaction.
  - Logged: sales, receipts opened, payments, returns, stock opening and adjustments, transfers, purchases, supplier payments, expenses, cash closing, product changes (old and new values), logins and failed logins.
  - Audit page with filters by date, area, user and branch. Owners see everything; Managers see their own branches. Menu link "Audit".
- **Sale reversal** (`services.reverse_sale()`, page "Reverse sale" on the invoice): Owner or Manager, with a reason. It returns everything not yet returned to stock, then settles the money like a return. The invoice is marked "Reversed".
- **Customer payment reversal** (`services.reverse_payment()`, a "Reverse" link on the customer's ledger): Owner or Manager, with a reason. The money is owed again, and reports and cash closing take it back out.
- **Migrations:**
  - `sales/0003`: `CustomerPaymentReversal`, `SaleReturn.is_reversal` and the ledger type `payment_reversal`.
  - `expenses/0003`: cash received can be net of reversals.
- 12 new tests (270 in total) pass on PostgreSQL 16.

## 2026-12-08 - Stage 9: sales and profit reports
- **New app `reports`** (no tables, D-27):
  - `sales_report()`: invoices, before discount, discounts, net sales, returns, cost of goods sold and gross profit, per day, month or year.
  - `money_received()`: money received and given back, by method.
  - `expenses_by_category()` and `profit_report()`: gross profit minus expenses = net profit.
- **Pages:** Reports, with Sales and Profit tabs, filtered by branch (one or all of yours) and date range. A menu link "Reports" for everyone. Salesmen see only their own sales, with no cost or profit.
- 11 new tests (258 in total) pass on PostgreSQL 16. They include checks that the report totals match the invoices, the customer ledger and the payments.

## 2026-12-08 - Stage 8: expenses, employees and daily cash closing
- **Owner answers (2026-12-08, D-26):** Head Office and branch expenses; no approval; opening cash = previous counted cash; Owner, Manager, Accountant or Salesman closes the day; each salary has an employee record.
- **New app `expenses`** (migrations `expenses/0001`, `0002` adds 8 categories):
  - Models: `ExpenseCategory`, `Employee`, `Expense`, `ExpenseReversal` and `CashClosing`.
  - `User.EXPENSE_ROLES`, `User.CLOSING_ROLES`, `can_handle_expenses`, `can_close_cash` and `can_work_at_head_office()`.
- **Services:**
  - `create_expense()`. A salary needs an active employee of the same branch.
  - `reverse_expense()`: Owner or Manager, with a reason.
  - `close_cash()` and `cash_preview()` work out expected cash from everything recorded since the last closing (cash only; reversals give it back). The branch row is locked while closing.
- **Pages:** Expenses (list, new, detail with reverse), Employees (list, new, edit, detail with salaries paid), and Cash closing (list, close the day with the expected figures shown, detail). Menu links: Expenses and Cash closing.
- 15 new tests (247 in total) pass on PostgreSQL 16.

## 2026-12-08 - Stage 7: returns and exchanges
- **Owner answers (2026-12-08, D-25):**
  - The value first lowers the invoice's due. The rest is given back, or kept as credit, which pays other dues at the branch first and then stays as an advance.
  - Each item comes back "back to stock" or "damaged".
  - Returns happen only at the selling branch.
  - A salesman's return needs Owner/Manager approval.
  - There is no time limit.
  - Value = what the customer paid; a free item is worth 0.
- **Models** (migration `sales/0002_returns`):
  - New: `SaleReturn` (pending, approved or rejected; decided once) and `SaleReturnItem`.
  - `CustomerPayment` gains `sale_return` and the method `return_credit`.
  - `CustomerLedgerEntry` gains the type `return` and the link `sale_return`; its CHECK is replaced by `customer_ledger_sign_and_link_v2`.
  - New CHECKs: return money adds up; a credit needs a customer; a refund needs a method; rejecting needs a reason; a return credit points to its return.
  - Returns live in the `sales` app (D-25).
- **`sales/services.py`:**
  - New: `create_return()`, `approve_return()`, `reject_return()`, `item_net_values()`, `quantity_returned()`, `return_credit()`.
  - `amount_due()` now subtracts returns.
  - Stock comes back only through `change_stock()` (type "return"). The sale row is locked while quantities are checked.
- **Pages:**
  - Invoice: a "Return / exchange" button and a list of returns; due and paid include returns.
  - Return form, with quantity and condition per line and the money choice.
  - Returns list with a status filter, a menu link "Returns", and the return page with Approve or Reject.
  - Return receipt (customer and office copy, printed on demand).
  - Sale receipt and customer account show returns.
- **Exchange** = a return kept as credit + a new sale (the credit is used automatically).
- 27 new tests (232 in total) pass on PostgreSQL 16, including two returns of the last unit at the same moment.

## 2026-12-08 - Receipt for a due payment (owner request after Stage 6)
- Money received on the customer account page (an old due or an advance) now has a printable receipt, customer copy and office copy (`PaymentReceiptView`, `templates/sales/payment_receipt.html`, `/sales/payments/<id>/receipt/<copy>/`). It opens from "Print receipt" and "Office copy" on the payment's ledger line and prints only when Print is clicked.
- It shows the amount and method, the invoices it paid, the advance kept, and the branch balance as at printing. Its number is `<branch code>-P<payment id>`.
- 4 new tests (205 in total) pass on PostgreSQL 16. No new models or migrations.

## 2026-12-08 - Stage 6: receipts printed on demand
- **Owner decision (2026-12-08, D-24):** the customer copy (money receipt) is needed; the office copy is optional. Both print only when someone clicks Print.
- **Invoice page:** new buttons "Print customer receipt" and "Print office copy"; each opens a print page in a new tab.
- **Print page** (`/sales/<id>/receipt/customer/` and `/office/`, `SaleReceiptView`, `templates/sales/receipt.html`): branch, invoice number and date, customer, salesman, items with price, discount and "(Free)", totals (VAT included), money received by method, the part used for older dues or kept as advance, the part paid from an advance, total paid and due on this invoice (as at printing), signature lines. The Print and Back buttons are hidden on paper (Tailwind `print:` styles; `static/css/app.css` rebuilt).
- No new models or migrations. Same visibility as the invoice: other branches get 404.
- 6 new tests (201 in total) pass on PostgreSQL 16.

## 2026-12-08 - Stage 5: customers, sales, invoices, dues and advances
- **New app `customers`** (migration `customers/0001`): shared `Customer`, phone normalised and unique; list with search by phone or name; new/edit forms.
- **New app `sales`** (migration `sales/0001`): `Sale`, `SaleItem`, `InvoiceCounter`, `CustomerPayment`, `PaymentAllocation`, `CustomerLedgerEntry` (append-only). The planned `payments` app is merged into `sales` (D-23). `PaymentMethod` moved to `common/choices.py`.
- **`sales/services.py`:** `create_sale()` saves the invoice, its lines, stock out, the ledger line, the payments and their allocations in one transaction. Invoice numbers come from a locked counter per branch (`HB-000001`). Discounts are per item and per invoice, percent or amount (D-22). The minimum price is checked (D-18). Free items (D-20). Cost = latest purchase price (D-21). VAT is included in prices. Walk-in sales must be paid in full.
- `receive_payment()` pays the oldest unpaid invoices at that branch first; anything left is an advance, used automatically on the next sale at that branch. Each branch has its own balance; old dues are paid only at their own branch.
- **Pages:** Sales (list with due, new sale with up to 8 items and 3 payment methods, invoice). Customers (list/search, new/edit, account with balances per branch, invoices and ledger, receive payment). Menu: Sales, Customers.
- `User.SALES_ROLES`, `User.PAYMENT_ROLES`, `user.can_sell`, `user.can_receive_payment`. `seed_demo_customers` (development only).
- Owner confirmed (2026-12-08): no discount limit by role; walk-in sales paid in full; one customer per phone.
- 46 new tests (195 in total) pass on PostgreSQL 16, including the ledger worked example from BUSINESS_RULES, two sales of the last unit at the same moment, and two simultaneous sales getting different invoice numbers.

## 2026-12-08 - Stage 4: stock transfers with receiver confirmation
- **New app `transfers`** (migration `transfers/0001`; `inventory/0004` adds movement type `transfer_return`): `StockTransfer` (pending, received, rejected, cancelled) and `StockTransferItem`.
- **`transfers/services.py`:** `send_transfer()` takes the goods out of the sender at once (in transit). `receive_transfer()` (receiving branch) adds them to the receiver. `reject_transfer()` (receiving branch) and `cancel_transfer()` (sending branch) need a reason and return the goods to the sender. The transfer row is locked, so it is decided only once. Stock moves only through `change_stock()`.
- **Database rules:** different branches; the decision fields match the status; reject/cancel need a reason; item quantity > 0; one line per product.
- **Who (owner, 2026-12-08):** Owner, Manager and Salesman send, receive, reject and cancel at their own branches; Accountants only view. Everyone sees the transfers of their own branches. Receiving is all or nothing.
- **Pages:** Transfers (list with status filter, new with up to 8 lines, detail, receive, reject, cancel). Menu link for everyone.
- 29 new tests (149 in total) pass on PostgreSQL 16, including receive and cancel at the same moment from two threads: exactly one succeeds.

## 2026-12-08 - Stage 3: suppliers, purchases and supplier payments
- **New app `purchasing`** (migration `purchasing/0001`; `inventory/0003` adds the stock movement type "purchase reversal"): `Supplier` (shared), `Purchase` and `PurchaseItem`, `SupplierPayment`, `PurchaseReversal`, `SupplierPaymentReversal`, `SupplierLedgerEntry`.
- **Company-wide supplier balance** (owner decision, D-19) = sum of ledger lines. Each line records its branch.
- **`purchasing/services.py`:** `create_purchase()` saves the purchase, lines, stock increase (through `change_stock`) and ledger line in one transaction, with an optional "paid now" payment. `pay_supplier()` (partial payments, any branch, overpayment refused, supplier row locked). `reverse_purchase()` and `reverse_supplier_payment()` need a reason and the Owner or that branch's Manager. A purchase can't be reversed if its goods are no longer in stock.
- **Database rules:** purchase total > 0; item quantity > 0, cost >= 0, one line per product; payment amount > 0; ledger amount != 0, its sign matches its type, and it points to exactly its purchase or payment; a reversal needs a reason and can happen once. Financial rows can't be edited or deleted (model and queryset refuse).
- **Pages:** Purchases (list, new with up to 8 lines, detail, reverse), Suppliers (list with balance, new/edit, detail with ledger, pay, reverse payment). Menu: Purchases and Suppliers for Owner, Manager, Accountant.
- `User.PURCHASE_ROLES`, `User.REVERSAL_ROLES`, `user.can_purchase`, `user.can_reverse`.
- `python manage.py seed_demo_purchasing` (development only): demo suppliers.
- **Recorded for Stage 5:** free items (SA-08, D-20) and the minimum price check (SA-07, D-18).
- 38 new tests; 120 tests pass on PostgreSQL 16.

## 2026-12-08 - Stage 2: owner's answers applied
- **Decimal quantities** (migration `inventory/0002`): pipes are sold by the metre and some items by the litre, so `Stock.quantity`, `StockMovement.quantity_change` and `quantity_after` are now `Decimal(12,2)`. New units Metre and Litre. `services.clean_quantity()` keeps pieces, sets, boxes, packets and rolls whole numbers, refuses more than 2 decimals and refuses `float`.
- **Minimum price** on every product (`Product.min_price`, required). Database CHECKs: >= 0 and not above the selling price. Sales (Stage 5) will refuse to sell below it. Existing products got 0 in the migration; set real values.
- **Everyone sees buying, selling and minimum prices** (owner decision; before: buying price hidden from Salesmen and Accountants).
- Accountants stay view-only for stock (owner confirmed).
- `seed_demo_inventory`: minimum prices and a pipe sold by the metre.
- 9 new tests; 82 tests pass on PostgreSQL 16.

## 2026-12-08 - Stage 2: products and inventory
- **Tailwind CSS v4 added** (D-10 now IMPLEMENTED). Source `tailwind/input.css`; the built `static/css/app.css` is committed so servers and CI need no build tool. Build command in `README.md` ("Styling"). Stage 1 pages restyled; flash messages shown on every page.
- **New app `inventory`** (migration `inventory/0001`): `Category`, `Product` (shared by all branches, no branch field), `Stock` (one row per branch and product) and `StockMovement` (append-only history).
- **Database rules:** stock quantity >= 0; one stock row per (branch, product); prices >= 0; product code unique; one opening-stock movement per (branch, product); an adjustment must have a reason; a movement's change is never 0. Movements cannot be edited or deleted (model and queryset refuse).
- **`inventory/services.py`:** `change_stock()` is the only function that changes stock: one transaction, row lock (`select_for_update`), refuses to go below zero, always writes a movement. `enter_opening_stock()` and `adjust_stock()` use it and check permission again (Owner, or Manager at their own branches).
- **Pages:** Stock (per branch, filter by branch and product), Stock history, Products (search), Categories, New/Edit product and category, Opening stock, Adjust stock. Menu links Stock and Products. Salesmen and Accountants see selling prices but not buying prices.
- `User.CATALOGUE_EDIT_ROLES`, `User.STOCK_CHANGE_ROLES`, `user.can_edit_catalogue`, `user.can_change_stock`, `user.can_work_at_branch(branch)`.
- Admin: categories and products editable (no delete); stock and movements read-only.
- `python manage.py seed_demo_inventory` (development only): demo categories, products and opening stock, entered through the service.
- 46 new tests (73 in total) pass on PostgreSQL 16, including a two-thread test where two people take the last unit at the same time: exactly one succeeds. Without the row lock this test fails (checked).

## 2026-12-08 - Managers can have several branches (owner decision C-1)
- `User.extra_branches` (new, migration `accounts/0003`): other branches a Manager looks after. `User.branch` stays as the required main branch.
- `User.visible_branch_ids()` (new) and `Branch.objects.visible_to(user)` now include a Manager's extra branches. Extra branches are ignored for other roles.
- Admin: "Extra branches" picker on the user page; saving extra branches for a non-Manager is refused.
- 6 new tests; 27 tests pass on PostgreSQL 16.
- Docs: D-16, REQUIREMENTS C-1/BR-05/question 9, DATABASE_DESIGN, PERMISSIONS, ROADMAP.

## 2026-12-08 - Stage 1 preparation, step 5: automated testing (CI)
- `.github/workflows/tests.yml` (new): GitHub Actions runs `check`, a missing-migrations check and all tests on PostgreSQL 16 for every push and pull request.
- `.gitignore` hardened: secrets (`.env*` except `.env.example`, keys, certificates, credential files), databases, backups, SQL dumps, CSV/Excel exports, uploads, logs. History scanned before the first push: no `.env` or real secret was ever committed (only the old dev fallback key and the documented demo password).

## 2026-12-08 - Stage 1 preparation, step 4: cleanups and doc fixes
- New `dashboard` app: the home page moved out of `branches` (`DECISIONS.md` D-14). URLs unchanged: `/` dashboard, `/branches/` branch list.
- `Branch.objects.visible_to(user)`: the branch filter is written once and reused.
- `User.BRANCH_LIST_ROLES` and `user.can_view_branch_list`: the menu no longer compares role names in the template.
- `seed_demo` moved from `branches` to `accounts` (it creates users).
- User tests moved to `accounts/tests.py`; new `dashboard/tests.py`; new tests for anonymous access and the menu link. 21 tests pass on PostgreSQL 16.
- Removed the empty placeholder `accounts/views.py`.
- Docs: status labels updated (Stage 1 IMPLEMENTED); Tailwind marked DECIDED (D-10); "every table has a branch" clarified for shared master data; new design points C-6 to C-10 (branch columns, in-transit stock, invoice numbering, allocation check, Head Office expenses); dependency rule stated precisely (D-15); README folder layout.

## 2026-12-08 - Stage 1 preparation, step 3: safe Owner creation and branch rule
- `accounts/models.py`: new `AppUserManager`; `createsuperuser` now creates role **Owner** (before: Salesman, who got 403).
- `accounts/models.py`: database CHECK constraint `non_owner_must_have_branch` (migration `accounts/0002_owner_role_and_branch_rule`). Before, only `clean()` checked it, and `create_user()` skips `clean()`.
- `seed_demo` now refuses to run when `DEBUG` is off, so demo users with a shared password cannot reach production.
- Tests: 8 new (6 in `accounts/tests.py`, 2 in `branches/tests.py`). 17 tests pass on PostgreSQL 16.
- Upgrade note: migration 0002 fails if an existing database already holds a non-owner user without a branch. Give that user a branch or role Owner first.

## 2026-12-08 - Stage 1 preparation, step 2: configuration and PostgreSQL
- `config/env.py` (new): reads settings from environment variables and an optional `.env` file, with no extra package.
- `config/settings.py`: `DEBUG` now defaults to **off**; no fallback secret key (the app refuses to start without one); database switched from SQLite to **PostgreSQL** read from `DB_*` variables; added `STATIC_ROOT`, `MEDIA_ROOT`, `STORAGES`, `CSRF_TRUSTED_ORIGINS`; HTTPS redirect, secure cookies and HSTS turn on automatically when `DEBUG` is off.
- `requirements.txt`: exact versions, `Django==5.2.20` (LTS) and `psycopg[binary]==3.3.9`.
- `.env.example` (new) lists every variable. `.gitignore` now also ignores `.env`, `staticfiles/`, `media/`, logs and editor folders.
- Verified: `check` has no issues; `migrate` runs on PostgreSQL 16; all 9 existing tests pass on PostgreSQL; `check --deploy` leaves only W005/W021 (HSTS subdomains/preload, deliberate); the app refuses to start without `DJANGO_SECRET_KEY`.

## 2026-12-08 - Stage 1 code and documentation imported into Git
- Stage 1 code (`apecwater-stage1.zip`) and this documentation set combined in one repository, first commit unchanged. The documentation README is kept as `docs/README.md`.
- Note: the entry below says the Stage 1 prototype was discarded; the owner has since supplied that Stage 1 code and it is now the project's base.

## 2026-12-08 - Documentation set created
- Created the `docs/` tree, `README.md` and `CLAUDE.md`.
- **No application code exists.** Every feature is PLANNED.
- A Stage 1 prototype (branches, users with roles, login, dashboard, 9 tests) was built and tested in a chat session, then discarded at the owner's request. Its lessons are recorded in `../project/DEVELOPMENT_ROADMAP.md`, `../security/PERMISSIONS.md`, `../security/SECURITY_GUIDE.md` and `DEBUGGING_GUIDE.md`.
