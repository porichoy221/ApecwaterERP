# Decisions

Status words: **DECIDED** = decision made, not yet built; **PENDING** = still open. Each entry: decision, why, alternatives, status. Add new entries at the bottom; do not rewrite history (mark old ones "superseded").

| ID | Decision | Status |
|---|---|---|
| D-01 | Python + Django, web-based | DECIDED |
| D-02 | Modular monolith | DECIDED |
| D-03 | Custom user model from the start | IMPLEMENTED |
| D-04 | One head branch enforced by the database | IMPLEMENTED |
| D-05 | `PROTECT` on branch/financial foreign keys | IMPLEMENTED for `User.branch`; DECIDED for later tables |
| D-06 | PostgreSQL in every environment (was: SQLite in development) | IMPLEMENTED |
| D-07 | Customer balance from an append-only ledger, per branch | DECIDED |
| D-08 | Stock = `Stock` table + `StockMovement` history | IMPLEMENTED (Stage 2) |
| D-09 | Reversals instead of edit/delete | DECIDED |
| D-10 | Tailwind CSS | IMPLEMENTED (Stage 2) |
| D-11 | Environment-based configuration | IMPLEMENTED |
| D-12 | One customer record, due split per branch | DECIDED |
| D-13 | Receiver confirms transfers; goods "in transit" meanwhile | IMPLEMENTED (Stage 4) |
| D-14 | Home page in its own `dashboard` app; branch scoping through queryset methods | IMPLEMENTED |
| D-15 | Dependency rule: foundation *models* never import business modules; any app's *views* may use `accounts.permissions` | DECIDED |
| D-16 | Manager may have several branches: main `branch` + `extra_branches` | IMPLEMENTED |
| D-18 | Fixed minimum price per product | IMPLEMENTED (field and sale check) |
| D-19 | Supplier balance is company-wide | IMPLEMENTED (Stage 3) |
| D-20 | Free items are a sale line with a 100% line discount | IMPLEMENTED (Stage 5) |
| D-21 | VAT included in prices; cost = latest purchase price | IMPLEMENTED (Stage 5) |
| D-22 | Discounts per item and per invoice, percent or fixed amount | IMPLEMENTED (Stage 5) |
| D-23 | Sales, customer payments and the customer ledger live in one `sales` app | IMPLEMENTED (Stage 5) |
| D-17 | Decimal stock quantities (whole numbers enforced for countable units); one `change_stock()` service is the only way to change stock | IMPLEMENTED |

## D-01 Python + Django
**Why:** built-in login, admin, ORM, migrations and security defaults suit a data-heavy business app; one language for everything; large community. **Alternatives:** Laravel, Node.js. Chosen by the project owner.

## D-02 Modular monolith
**Why:** one deployable unit is simple to run, debug and back up; apps keep code organised. **Alternative:** microservices - more moving parts and no benefit at this size. **Trade-off:** all modules share one database; discipline (dependency rules in `MODULE_GUIDE.md`) keeps them separate.

## D-03 Custom user model
**Why:** Django cannot cleanly switch user models after the first migration; adding `role` and `branch` later would be painful. **Trade-off:** none worth noting; it costs a few lines now. **Remember:** also provide a safe first-Owner creation, because Django's default `createsuperuser` skips validation and uses the default role. **IMPLEMENTED 2026-12-08:** `accounts.models.AppUserManager` makes `createsuperuser` create an Owner, and the database constraint `non_owner_must_have_branch` rejects any non-owner without a branch.

## D-04 One head branch by constraint
**Why:** a rule that must never break belongs in the database, so no code path or admin edit can violate it. **Alternative:** a Python check only (can be bypassed). Verified in a discarded prototype: the constraint worked.

## D-05 PROTECT
**Why:** deleting a branch or user must not silently delete related records. **Trade-off:** deleting needs an explicit step; use `is_active=False` instead.

## D-06 PostgreSQL everywhere (originally: SQLite then PostgreSQL)
**Why:** SQLite needs no setup, fast for learning and early stages. PostgreSQL is the confirmed production database (safe concurrent writes, row locks, better backup tooling). **Risk:** row locking and concurrency differ between them. **Decision update:** use PostgreSQL in development from Stage 1 so stock logic is tested where it will run. **Implemented 2026-12-08:** `config/settings.py` uses only PostgreSQL; SQLite support was removed.

## D-07 Ledger
**Why:** a stored "due" number cannot explain itself and is easily corrupted; summing append-only lines always can be audited and reversed. **Alternative:** a balance column updated in place (rejected: silent errors). **Trade-off:** balances are computed; add indexes or a cached total later if slow.

## D-08 Stock and movements
**Why:** `Stock` answers "how many now" fast; `StockMovement` answers "why". Both change in one transaction. **Alternative:** compute stock only from movements (slower, simpler); revisit if the two ever disagree.

## D-09 Reversals
**Why:** confirmed requirement: no silent edits; keeps history for audits and disputes.

## D-10 Tailwind CSS (open)
Requirement lists it. Options: (a) add Tailwind through its standalone build step; (b) keep plain CSS. Decide before building many pages, because restyling later costs more. Record the choice here. **2026-12-08: Tailwind CSS chosen** (it is in the owner's confirmed technology list). Stage 1 pages still use `static/css/app.css`; add Tailwind (standalone CLI, no Node.js needed) before Stage 2 pages are styled, and record the build command in `README.md`. **IMPLEMENTED 2026-12-08 (Stage 2):** Tailwind v4.3.5; source `tailwind/input.css`, output `static/css/app.css`. The built file is committed (trade-off: a rebuild is needed after changing classes in templates, but servers and CI need no build tool). Reusable classes (`panel`, `btn`, `btn-primary`, `data-table`, `tag`) are defined once in `input.css`.

## D-11 Environment configuration
**Why:** the same code must run on a laptop, a VPS or several servers (`SCALABILITY.md`). Applies to database settings too; production must refuse to start if secrets are missing. **Implemented 2026-12-08:** `config/env.py` reads the variables (and an optional `.env` file in development) without any extra package; the app refuses to start without `DJANGO_SECRET_KEY` and the `DB_*` values; `DEBUG` defaults to off. All variables are listed in `.env.example`.

## D-12 Shared customer, branch-split due
**Why:** the same person may buy at two branches; one record avoids duplicates while each branch's due stays separate, as required.

## D-13 Transfers
**Why:** confirmation catches lost or wrong goods; "in transit" keeps the books truthful. Details are in `BUSINESS_RULES.md`. **IMPLEMENTED 2026-12-08 (Stage 4):** app `transfers`; stock leaves the sender on send (`transfer_out`), enters the receiver on confirmation (`transfer_in`), goes back on reject/cancel (`transfer_return`). In-transit is derived from pending transfers (C-7). The owner allowed Salesmen as well as Managers to send, receive, reject and cancel at their own branches; Accountants only view.

## D-14 Dashboard app and branch scoping
**Why:** the home page will show numbers from many modules (sales, stock, dues), so it does not belong inside `branches`; a small `dashboard` app that only reads keeps `branches` about branches. Branch filtering is written once as a queryset method (`Branch.objects.visible_to(user)`) and every later model gets the same kind of method, so no view writes its own filter. **Alternative:** a filter in each view (rejected: forgetting it once leaks another branch's data).

## D-15 Dependency rule, stated precisely
**Why:** every app's pages must check roles, and the role check lives in `accounts.permissions`; forbidding `branches` from importing `accounts` entirely would force duplicating it. The rule that prevents tangles is about models: `branches/models.py` never imports `accounts`, and foundation models never import business modules. Views may use `accounts.permissions` and `accounts.models.User` role constants.

## D-16 Several branches per Manager
**Decision (owner, 2026-12-08):** a Manager can look after several branches. **How:** every non-owner keeps one *main* `branch` (still required by the database constraint, and used for things like "which branch is this salesman selling at"); Managers additionally get `extra_branches`. All filtering goes through `User.visible_branch_ids()` and `Branch.objects.visible_to(user)`, so later modules get multi-branch Managers for free. **Alternative:** replace `branch` with a many-to-many for everyone (rejected: the database could no longer guarantee that every non-owner has a branch, and salesmen need exactly one). **Safety:** extra branches are ignored for roles other than Manager, and the admin form refuses them.

## D-17 Stock quantities and one stock service
**Original decision (Stage 2, 2026-12-08), superseded by the update below:** `Stock.quantity` and `StockMovement.quantity_change` were whole numbers (`IntegerField`). Every stock change goes through `inventory.services.change_stock()`, which locks the stock row, refuses to go below zero and writes a movement in the same transaction; the database CHECK `stock_quantity_not_negative` is the last guard. **Why:** water purifiers, filters and parts are counted in pieces; one door means the safety checks can never be skipped. **Update (owner, 2026-12-08):** pipes are sold by the metre and some items by the litre, so the quantity fields are now `DecimalField(12,2)` (migration `inventory/0002`). Units Metre and Litre may have decimals; every other unit must be a whole number (`services.clean_quantity()`). **Alternative:** compute stock only from movements (rejected for now, see D-08). **Also:** `StockMovement` has no `reversal_of` field yet; in Stage 2 a mistake is corrected by a new adjustment with a reason. The general reversal workflow comes in Stage 10.

## D-18 Fixed minimum price per product
**Decision (owner, 2026-12-08):** every product has a fixed minimum price (`Product.min_price`, required). The database refuses a negative minimum or one above the selling price. **Why:** protects margins when salespeople negotiate. **Planned:** the sale service (Stage 5) refuses any line priced below the minimum. **Open:** whether an Owner or Manager may override it on a single sale (ask before Stage 5).

## D-19 Company-wide supplier balance
**Decision (owner, 2026-12-08):** one balance per supplier for the whole company; any branch may pay it. **How:** `SupplierLedgerEntry` lines (purchase +, payment -, reversals undo) summed per supplier; each line still has a `branch` saying where it happened, so stock and branch cash stay right. Viewing suppliers and purchases is company-wide for purchasing roles (Owner, Manager, Accountant); entering purchases and payments is limited to the user's own branches; reversing to the Owner and the Manager of that branch. **Alternative:** per-branch balances like customers (recommended, not chosen: the owner prefers one amount per supplier). **Concurrency:** payments lock the supplier row (`select_for_update`) so two payments cannot together exceed the balance.

## D-20 Free items
**Decision (owner, 2026-12-08), to build in Stage 5:** any salesman may give an item free; no reason; no separate report. **Design:** a normal sale line at the normal unit price with a line discount equal to the line amount (line total 0), marked `is_free`. Stock goes down through `change_stock()` like any sale. The receipt prints the price, the discount and "Free". The minimum-price rule (D-18) checks the price before discount, so a free line never breaks it; a discounted (not free) line must stay at or above the minimum. **Why not a 0 price:** the receipt must show the item's value, and reports can still show the value given away. **Open:** the general discount rules (question 3) still need answers before Stage 5.

## D-21 VAT and cost method
**Decision (owner, 2026-12-08):** VAT is included in product prices; invoices show no separate VAT line (they say "VAT included"). The cost of an item sold is the **latest purchase price**: the unit cost of the most recent purchase of that product, company-wide, ignoring reversed purchases; if it was never purchased, the product's reference buying price. The cost is copied onto `SaleItem.unit_cost` when the sale is saved, so later purchases never change old profit. **Alternatives:** average cost, FIFO (not chosen).

## D-22 Discounts
**Decision (owner, 2026-12-08):** a discount can be given on an item and on the whole invoice ("both"), and each can be a percentage or a fixed taka amount ("both"; this second reading was stated back to the owner and not corrected). Only the resulting taka amount is stored (`SaleItem.line_discount`, `Sale.invoice_discount`). The minimum price (D-18) is checked on each item after its discount, and on the total after the invoice discount; free items (D-20) are exempt. **No limit by role** (owner, 2026-12-08).

## D-23 One `sales` app for sales, customer payments and ledger
**Decision (Stage 5):** `MODULE_GUIDE.md` planned separate `sales` and `payments` apps, but `PaymentAllocation` points to `Sale` and the sale service creates payments, so the two would import each other. They are one app, `sales`. Customers stay in their own app (`customers`, no money). The shared list of payment methods moved to `common/choices.py` so purchasing and sales both use it. Walk-in sales (no customer) are allowed only when paid in full (confirmed by the owner, 2026-12-08). One customer per phone number (confirmed by the owner, 2026-12-08; `Customer.phone` is unique).

## D-24 Receipts printed on demand
**Decision (owner, 2026-12-08), built in Stage 6:** the customer copy (money receipt) is needed; the office copy is optional and printed only when the office needs it. Neither prints by itself: each prints only when someone clicks Print. **How:** the invoice page has two buttons, "Print customer receipt" and "Print office copy". Each opens a print page (`/sales/<id>/receipt/customer/` or `/office/`) in a new tab, and the page's Print button calls the browser's print. The browser's print dialog picks the printer and paper. The receipt shows the branch, invoice number and date, customer, salesman, each item with price, discount and "(Free)", the totals ("VAT included"), the money received by each method, any part that paid older dues or became an advance, any part paid from an advance, the total paid and the due on this invoice. Paid and due are worked out when the page is printed, so a reprint after a later payment shows the new due (the receipt says "as at printing"). **Payment receipt (owner, 2026-12-08, added after Stage 6):** money received on the customer account page (an old due or an advance) has its own receipt, customer and office copy, opened from the "Print receipt" and "Office copy" links on that payment's ledger line (`/sales/payments/<id>/receipt/customer/`). It shows the amount and method, which invoices it paid, what is kept as advance, and the balance at that branch as at printing. Its number is `<branch code>-P<payment id>` (for example `HB-P000003`): unique, but not a running number per branch. A payment taken with a sale is on that sale's receipt instead. **Not built:** logging who printed (audit log, Stage 10; the server can only see that the page was opened, not that it was printed); a thermal-printer (80 mm) layout: the page fits A4/A5, and the paper size is PENDING CONFIRMATION.

## D-25 Returns and exchanges
**Decision (owner, 2026-12-08, "all yes" to the six proposals), built in Stage 7:**
1. Money: the value first lowers what is still due on that invoice. The salesman then chooses for the rest: give it back (by a payment method), or keep it as credit. Credit pays the customer's other dues at that branch, oldest first, and the rest stays as an advance.
2. Each returned item is "back to stock" or "damaged". Damaged items are recorded, not restocked.
3. Returns happen only at the branch of the sale.
4. Owner and Manager returns take effect at once. A salesman's return waits for an Owner or Manager of that branch to approve or reject it (rejecting needs a reason).
5. There is no time limit.
6. Value = what the customer paid: the line total minus its share of the invoice discount, shared in proportion to line totals. A free item is worth 0.

**How:**
- `SaleReturn` and `SaleReturnItem` live in the `sales` app, not a separate `returns` app, because ledger lines and payments must point to returns. This is the same reason as D-23.
- The credit is a `CustomerPayment` with method `return_credit`, so the existing oldest-first allocation and automatic advance work unchanged.
- An **exchange** is a return kept as credit followed by a normal new sale, which uses the credit automatically.
- The quantity check locks the sale row, so two returns of the last unit cannot both pass (tested).
- Return numbers are `<branch code>-R<return id>`. A printable return receipt (customer and office copy) works like D-24.

**Not built:**
- A report of damaged items.
- A refund of credit already kept as an advance. The credit is used on a later sale.
- Cash-closing use of refunds (Stage 8 will count `SaleReturn.refunded` by method).

## D-26 Expenses, employees and daily cash closing
**Decisions (owner, 2026-12-08), built in Stage 8:**
1. Expenses can be for a branch or for the Head Office.
2. An expense counts at once, with no approval, whoever enters it.
3. Opening cash = the previous closing's counted cash.
4. The Owner, or a Manager, Accountant or Salesman of the branch, closes the day.
5. Each salary is linked to an employee record.

**How:**
- **Head Office** = `Expense.branch` (and `Employee.branch`) left empty (C-10). Only the Owner, and expense staff who can see the head branch, see or enter it.
- **Who enters:** expenses and employees: Owner, Manager and Accountant. Reversing an expense: Owner or Manager, with a reason. Expenses are never edited or deleted.
- **Salaries:** the category "Salary/bonus" has `needs_employee`. A salary expense must name an active employee of the same branch. The employee page lists every salary paid.
- **Cash closing:** counts physical **cash** only: customer cash payments (not return credits), cash refunds of approved returns, cash expenses and cash supplier payments, minus reversals of those. Everything is counted from the previous closing's save time to now, so an entry made after a day is closed counts in the next closing and is never lost. The branch row is locked while closing, so two closings can't run at once. Database CHECKs make the expected cash and the difference add up.

**Not built:**
- Automatic payroll (monthly salary sheets).
- A breakdown of bKash, bank and other methods in the closing.
- Reopening a closed day.

## D-27 Reports read the saved records
**Decision (Stage 9):** reports have no tables of their own. `reports.services` adds up the saved sales, sale lines, approved returns, payments and expenses, so a report can never disagree with the ledger (tested: net sales = ledger sale lines + walk-in totals; money received = payments without return credits).
- **Returns** count on the day they are approved.
- **Cost** uses the unit cost saved on each sale line. Items returned back to stock take their cost back; damaged ones do not.
- **Periods** are any date range, per day, month or year (Asia/Dhaka dates).
- **Salesman:** sees only his own sales, with no cost or profit.
- **Head Office expenses** are in the profit report only when it covers all branches, for users who may see them.

**Not built:** dedicated reports for purchases, stock value, transfers, dues and advances, salaries and cash closing. These are on their own pages for now and are listed for after launch.

## D-28 Audit log and reversals of sales and payments
**Decision (Stage 10):**
- **Audit log:** an append-only `AuditLog`, written only through `audit.services.record()`. It is called inside each service's transaction, so a failed action leaves no entry (tested). Logins and failed logins are logged through Django signals. Owners see every entry; Managers see the entries of their branches. Entries with no branch (failed logins) are Owner only.
- **Sale reversal:** built as a full return marked `is_reversal`, with the reason in its note (CHECK). The return machinery already moves stock and money correctly, so nothing new can drift. It is refused while a salesman's return of that sale is waiting.
- **Payment reversal:** a `CustomerPaymentReversal` plus a `+amount` ledger line. The payment's allocations stop counting wherever paid amounts are computed (invoice due, advances, sales list), and reports and cash closing subtract it. A return credit cannot be reversed on its own. A walk-in sale's payment is corrected by reversing the sale.

**Not built:** reversal of a return (enter a new sale instead) and logging of role changes made in the admin.

## D-29 How the ERP runs on a server and how it is backed up
**Decision (Stage 11):**
- **Server:** one Linux server (Ubuntu 24.04 suggested) running PostgreSQL, Gunicorn (as a systemd service) and Nginx in front with a free Let's Encrypt certificate. No containers, queues or extra services (CLAUDE.md). Gunicorn is the only new package: Django's own `runserver` is for development only and must not face the internet.
- **Static files:** served by Nginx directly, so no extra package (WhiteNoise) is needed.
- **Visitor IP:** behind Nginx, `DJANGO_BEHIND_PROXY=1` takes the IP from `X-Real-IP`, which our Nginx config always overwrites. Off by default so the header cannot be faked without Nginx.
- **Backups:** `pg_dump` once a day at 02:00 Bangladesh time by a systemd timer, each file checked by reading it back, 30 days kept on the server, optional off-server copy with `rclone`.
- **Restore drill:** `deploy/restore_drill.sh` restores into a new database and compares a data fingerprint (rows, highest id and column totals per table) with the live database.

**PENDING CONFIRMATION from the owner:** hosting provider and server size, domain name, the off-server backup place, the retention period, and whether a failed backup should send a notification.

## D-30 New look from the owner's UI reference, search and printing
**Decision (2026-12-08, owner's request with 4 reference screenshots):**
- **Layout:** a left sidebar with icons (collapses to an icon rail, becomes a drawer on phones), a top bar with the search box (Ctrl K), the user's branch ("All branches" for the owner) and a user menu. Colours, Inter font, cards, KPI cards, tables and status chips follow the reference. Icons are Lucide SVG files (ISC licence, `static/icons/`), the font is Inter (SIL Open Font Licence), both copied as files: no new Python or JavaScript package, no CDN.
- **Branch switcher:** the reference shows one. It is **not built**: users already see only their own branches, and an owner filters by branch on each list and report. It shows the branch as a label. (PENDING CONFIRMATION if a real switcher is wanted.)
- **Status chips** always show a word and an icon next to the colour. The tone comes from one table in `dashboard/templatetags/ui.py`.
- **Dashboard:** today's sales after returns, money received, customer dues on invoices, transfers waiting to be received, and the last 8 invoices. A salesman sees only his own sales and money (like Reports, D-27).
- **Search** (`/search/`): invoices (only from branches the user can see; an exact invoice number opens it), customers, products.
- **Printing:** a Print button on reports, sales, returns, expenses, the customer page (with a printer link per invoice) and the audit log. The printout hides the menu, buttons and filters and adds "Printed <date> by <user>"; reports also print the branch and dates used. "Print all N" opens a long list with every row (`?print=1`, `common/printing.PrintAllMixin`) and starts printing.

## D-31 New customers and suppliers are added from the sale and purchase pages
**Decision (owner request 2026-12-08):**
- **Sale page:** phone, name and an optional email. A phone that is already a customer uses that customer: the typed name and email do not change it, so edit the customer for that. A new phone needs a name, and the customer is added when "Save sale" is clicked. While typing, the page looks the phone up (`/customers/lookup/`) and shows "Existing customer" or "New customer". Phone and name empty means a walk-in. A name without a phone is refused, because the phone is how a customer is found (one customer per phone, D-12).
- **Purchase page:** choose a supplier from the list, or type a new name with an optional phone and email. A typed name that already exists (any capitals) uses that supplier. An inactive one is refused.
- **Safe:** the new customer or supplier is added in the same transaction as the sale or purchase, so if saving fails, nothing new is kept. Each one is written to the audit log (`customer.create`, `supplier.create`). Customers and suppliers have a new optional `email` field (migrations `customers/0002`, `purchasing/0002`).
- **Who:** anyone who may sell may add a customer this way, as on the customer page (PAYMENT_ROLES). Anyone who may purchase may add a supplier.

## D-32 Returns and exchanges are entered from the Returns page, with an Exchange choice
**Decision (owner request 2026-12-08: "returns and exchanges don't work properly, make it possible to enter them"):**
- **Start:** Returns → "New return / exchange". Find the invoice by number (it opens straight away), customer phone or name. Only invoices of branches where the user may take returns are listed. The "Return / exchange" button on the invoice still works.
- **Three choices** on the return page: *Exchange for other items* (the default), *Give the money back*, *Keep as credit for later*. "Give back by" shows only for money back.
- **Exchange:** saved as a return kept as credit, with `SaleReturn.is_exchange` (migration `sales/0004`). A CHECK ensures it is credit and not a reversal. When it is approved at once (Owner/Manager), the new-sale page opens for the same customer and branch with a note "Exchange for return ...". The credit pays for the new items automatically, so the customer pays only the difference, and anything left stays as credit. A salesman's exchange waits for approval as before. After approval, the return page shows "Make exchange sale".
- **Walk-in exchange or credit:** type the customer's phone and name, and a new customer is added (D-31) in the same transaction as the return.
- No change to how stock and money move: the return and the new sale use the existing rules (D-25).

## D-33 A transfer's status can be changed after it is entered
**Decision (owner request 2026-12-08: "after a transfer is entered, an edit option is needed so the status can be changed later"):**
- **"Change status" page** (on the transfer and in the list):
  - **In transit:** received, rejected or cancelled, with the same rules as before (receiver / sender, Owner, Manager or Salesman).
  - **Decided:** an Owner or a Manager of the branch that now holds the goods can put the transfer back "in transit" or choose another status, with a reason. The receiver holds the goods after "received" and the sender holds them after "rejected" or "cancelled".
- **Safe:** nothing is edited away (CLAUDE.md rule 4).
  - The stock moves back first through `change_stock`, as a "Transfer out" movement with the reason. This is refused if the goods are gone (for example, sold), and then nothing changes.
  - Every step is a row in the new append-only `TransferStatusChange` (migration `transfers/0002`), shown as "History" on the transfer, plus `transfer.reopened` in the audit log.
  - The transfer row shows the current status. Its old decision is kept in the history.
- **Not built:** editing the items or quantities of a sent transfer. Cancel it and send a new one, so stock always matches the movements.

