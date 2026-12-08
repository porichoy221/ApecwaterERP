# Database Design

Status: `Branch` and `User` are IMPLEMENTED (migrations `branches/0001`, `accounts/0001`-`0003`). `Category`, `Product`, `Stock` and `StockMovement` are IMPLEMENTED (Stage 2, migrations `inventory/0001`-`0002`). The purchasing models are IMPLEMENTED (Stage 3, migration `purchasing/0001`). The transfer models are IMPLEMENTED (Stage 4, migration `transfers/0001`; `inventory/0004` adds the movement type `transfer_return`). Customer and sales models are IMPLEMENTED (Stage 5, migrations `customers/0001`, `sales/0001`). Return models are IMPLEMENTED (Stage 7, migration `sales/0002_returns`). Expense, employee and cash-closing models are IMPLEMENTED (Stage 8, migrations `expenses/0001`-`0003`). Audit and reversal models are IMPLEMENTED (Stage 10: `audit/0001`, `sales/0003`; `SaleReturn.is_reversal`; ledger type `payment_reversal` +amount links its payment; `CashClosing.cash_received` is net of reversed cash payments). Everything else under "Business models" is PLANNED.

## Foundation models (IMPLEMENTED)

### `Branch`
| Field | Type | Notes |
|---|---|---|
| `name` | CharField(100) | unique |
| `code` | CharField(10) | unique; used in invoice numbers (HB, SB1) |
| `address`, `phone` | Text / Char | optional |
| `is_head` | Boolean | default False |
| `is_active` | Boolean | default True; deactivate instead of deleting |
| `created_at` | DateTime | automatic |

Constraint: a **partial unique constraint** on `is_head` where `is_head = True` so the database allows only one head branch.

### `User` (custom, extends `AbstractUser`; set `AUTH_USER_MODEL` before the first migration)
| Field | Type | Notes |
|---|---|---|
| `role` | CharField, choices | owner, manager, accountant, salesman |
| `branch` | ForeignKey to Branch | main branch; nullable (Owner only); `on_delete=PROTECT` |
| `extra_branches` | ManyToMany to Branch | Managers only: other branches they look after; ignored for other roles |

Rules: non-owner must have a branch (model `clean()` for forms **and** database CHECK constraint `non_owner_must_have_branch`, IMPLEMENTED). `createsuperuser` always creates an Owner (custom manager `AppUserManager`, IMPLEMENTED). A Manager sees their main branch plus `extra_branches`; everyone else sees only their main branch (`User.visible_branch_ids()`, IMPLEMENTED, D-16).

```mermaid
erDiagram
    BRANCH ||--o{ USER : "main branch (nullable for Owner)"
    BRANCH }o--o{ USER : "extra branches (Managers)"
```

## Inventory models (IMPLEMENTED, Stage 2, app `inventory`)

### `Category` (shared, no branch)
| Field | Type | Notes |
|---|---|---|
| `name` | CharField(100) | unique |
| `is_active` | Boolean | deactivate instead of deleting |
| `created_at` | DateTime | automatic |

### `Product` (shared, no branch)
| Field | Type | Notes |
|---|---|---|
| `code` | CharField(30) | unique |
| `name` | CharField(150) | |
| `category` | FK Category | `PROTECT` |
| `model_name` | CharField(60) | optional manufacturer model |
| `unit` | choices | pcs, set, box, pkt, roll (whole numbers); m (metre), l (litre) (decimals allowed) |
| `buying_price`, `selling_price` | Decimal(12,2) | CHECK >= 0; buying price is a reference only (real costs come from purchases) |
| `min_price` | Decimal(12,2) | required; CHECK >= 0 and <= `selling_price`; sales may not go below it (D-18) |
| `is_active` | Boolean | deactivate instead of deleting |
| `created_at`, `updated_at` | DateTime | automatic |

### `Stock` (per branch)
| Field | Type | Notes |
|---|---|---|
| `branch`, `product` | FK | `PROTECT`; **unique together** (`one_stock_row_per_branch_product`) |
| `quantity` | Decimal(12,2) | **CHECK >= 0** (`stock_quantity_not_negative`); whole numbers except metre/litre (D-17) |
| `updated_at` | DateTime | automatic |

Changed **only** by `inventory.services.change_stock()`.

### `StockMovement` (per branch, append-only)
| Field | Type | Notes |
|---|---|---|
| `branch`, `product` | FK | `PROTECT` |
| `movement_type` | choices | opening, adjustment (used now); purchase, transfer_out, transfer_in, sale, return (later stages) |
| `quantity_change` | Decimal(12,2) | + in / - out; CHECK != 0 |
| `quantity_after` | Decimal(12,2) | stock right after; CHECK >= 0 |
| `reason` | Text | CHECK not empty for adjustments |
| `created_by` | FK User | `PROTECT` |
| `created_at` | DateTime | automatic; index (branch, product, created_at) |

Partial unique constraint `one_opening_per_branch_product`: opening stock only once per branch and product. `save()` refuses updates; `delete()` and queryset `update()`/`delete()` refuse.

## Purchasing models (IMPLEMENTED, Stage 3, app `purchasing`)
All money fields are `Decimal(12,2)`. Every financial table here is append-only (model `save()`/`delete()` and queryset `update()`/`delete()` refuse) and every foreign key is `PROTECT`.

| Model | Fields | Database rules |
|---|---|---|
| `Supplier` (shared, no branch) | name (unique), phone, email (optional, D-31), address, is_active, created_at | deactivate instead of deleting |
| `Purchase` | branch, supplier, bill_no, purchase_date, total, note, created_by, created_at | total > 0 |
| `PurchaseItem` | purchase, product, quantity (Decimal), unit_cost, line_total | quantity > 0; unit_cost >= 0; unique (purchase, product) |
| `PurchaseReversal` | purchase (one-to-one), reason, created_by, created_at | reason not empty; once per purchase |
| `SupplierPayment` | branch (who paid), supplier, amount, method, paid_on, purchase (optional, "paid now"), note, created_by, created_at | amount > 0 |
| `SupplierPaymentReversal` | payment (one-to-one), reason, created_by, created_at | reason not empty; once per payment |
| `SupplierLedgerEntry` | supplier, branch (where it happened), entry_type, amount (signed), purchase or payment, created_by, created_at | amount != 0; purchase/payment_reversal > 0, payment/purchase_reversal < 0; points to exactly its purchase or payment |

Supplier balance = sum of `SupplierLedgerEntry.amount` for the supplier over **all** branches (D-19). Positive = we owe.

## Transfer models (IMPLEMENTED, Stage 4, app `transfers`)
| Model | Fields | Database rules |
|---|---|---|
| `StockTransfer` | from_branch, to_branch, status (pending/received/rejected/cancelled), note, created_by, created_at, decided_by, decided_at, decision_reason | from_branch != to_branch; pending has no decision, every other status has decided_by and decided_at; rejected/cancelled need a reason |
| `StockTransferItem` | transfer, product, quantity (Decimal) | quantity > 0; unique (transfer, product) |
| `TransferStatusChange` (D-33) | transfer, from_status (empty = sent), to_status, changed_by, changed_at, reason | append-only (save/delete refused after creation); one row per status change |

All foreign keys `PROTECT`. Status changes only through `transfers.services` (row locked). In-transit stock = items of pending transfers.

## Customer and sales models (IMPLEMENTED, Stage 5, apps `customers` and `sales`)
Money fields `Decimal(12,2)`; all foreign keys `PROTECT`; every `sales` table except `InvoiceCounter` is append-only.

| Model | Fields | Database rules |
|---|---|---|
| `Customer` (shared) | name, phone (normalised digits), email (optional, D-31), address, is_active, created_at | phone unique |
| `InvoiceCounter` | branch (one-to-one), last_number | locked with `select_for_update` per sale |
| `Sale` | branch, invoice_no, customer (null = walk-in), salesman, subtotal, line_discount_total, invoice_discount, total, note, created_at | invoice_no unique; total >= 0; discounts >= 0; total = subtotal - line discounts - invoice discount |
| `SaleItem` | sale, product, quantity, unit_price, line_discount, line_total, is_free, unit_cost | quantity > 0; money >= 0; free line total = 0; one line per product |
| `CustomerPayment` | branch, customer (null only with a walk-in sale), sale (if taken with a sale), amount, method (the six methods, or `return_credit`), note, received_by, sale_return (Stage 7), created_at | amount > 0; customer or sale required; method `return_credit` exactly when sale_return is set (and a customer) |
| `PaymentAllocation` | IMPLEMENTED, see above | |
| `CustomerLedgerEntry` | customer, branch, entry_type (sale/payment/return), amount, sale or payment or sale_return, created_by, created_at | sale > 0 and links only its sale; payment < 0 and links only its payment; return < 0 and links only its return |
| `SaleReturn` (Stage 7) | branch, sale, customer, status (pending/approved/rejected), settlement (refund/credit), is_exchange (D-32), refund_method, note, credit_total, applied_to_invoice, refunded, credited, requested_by, created_at, decided_by, decided_at, rejection_reason | money >= 0; decided fields match status; reject needs reason; approved: credit_total = applied + refunded + credited; credit needs a customer, refund needs a method; an exchange is kept as credit and is not a reversal. Not append-only: decided once, under a row lock |
| `SaleReturnItem` (Stage 7) | sale_return, sale_item, quantity, condition (restock/damaged), credit | quantity > 0; credit >= 0; one line per invoice line |

Balance for (customer, branch) = sum of `CustomerLedgerEntry.amount` (positive due, negative advance). Due of an invoice = total - its allocations - the `applied_to_invoice` of its approved returns. Advance = unallocated part of payments (including return credits). Returned quantity of a line (approved + waiting) never exceeds the quantity sold (service check under a lock on the sale).

## Business models

```mermaid
erDiagram
    BRANCH ||--o{ STOCK : holds
    PRODUCT ||--o{ STOCK : "stocked as"
    CATEGORY ||--o{ PRODUCT : groups
    BRANCH ||--o{ STOCKMOVEMENT : records
    PRODUCT ||--o{ STOCKMOVEMENT : concerns
    SUPPLIER ||--o{ PURCHASE : supplies
    BRANCH ||--o{ PURCHASE : buys
    PURCHASE ||--o{ PURCHASEITEM : contains
    SUPPLIER ||--o{ SUPPLIERPAYMENT : receives
    BRANCH ||--o{ STOCKTRANSFER : sends
    BRANCH ||--o{ STOCKTRANSFER : receives
    STOCKTRANSFER ||--o{ STOCKTRANSFERITEM : contains
    CUSTOMER ||--o{ SALE : buys
    BRANCH ||--o{ SALE : at
    USER ||--o{ SALE : sells
    SALE ||--o{ SALEITEM : contains
    SALE ||--o{ PAYMENT : "paid by"
    CUSTOMER ||--o{ LEDGERENTRY : "balance per branch"
    BRANCH ||--o{ LEDGERENTRY : owns
    PAYMENT ||--o{ PAYMENTALLOCATION : "split into"
    SALE ||--o{ PAYMENTALLOCATION : "settled by"
    SALE ||--o{ SALERETURN : "returned in"
    BRANCH ||--o{ EXPENSE : incurs
    EXPENSECATEGORY ||--o{ EXPENSE : groups
    BRANCH ||--o{ CASHCLOSING : closes
    USER ||--o{ AUDITLOG : performs
```

| Model | Purpose | Key constraints |
|---|---|---|
| `Category`, `Product`, `Stock`, `StockMovement` | IMPLEMENTED, see above | |
| `Supplier`, `Purchase`, `PurchaseItem`, `SupplierPayment`, `SupplierLedgerEntry` | IMPLEMENTED, see above | |
| `StockTransfer`, `StockTransferItem` | IMPLEMENTED, see above | |
| `Customer` | IMPLEMENTED, see above | |
| `Sale`, `SaleItem` | IMPLEMENTED, see above | |
| `Payment` | IMPLEMENTED as `CustomerPayment`, see above | |
| `PaymentAllocation` | IMPLEMENTED, see above | |
| `LedgerEntry` | IMPLEMENTED as `CustomerLedgerEntry`, see above | |
| `SaleReturn`, `SaleReturnItem` | IMPLEMENTED (Stage 7), see above | |
| `ExpenseCategory` | IMPLEMENTED: name (unique), needs_employee, is_active; 8 categories added by migration | |
| `Employee` | IMPLEMENTED: name, phone, designation, branch (null = Head Office), monthly_salary, joined_on, is_active | salary >= 0; never deleted |
| `Expense` | IMPLEMENTED: branch (null = Head Office), category, amount, spent_on, method, description, employee (salary/bonus), created_by, created_at | amount > 0; never edited or deleted |
| `ExpenseReversal` | IMPLEMENTED: expense (one-to-one), reason, created_by, created_at | reason not empty |
| `CashClosing` | IMPLEMENTED: branch, date, opening_cash, cash_received, cash_refunds, cash_expenses, cash_supplier_payments, expected_cash, counted_cash, difference, note, period_start, closed_at, closed_by | unique (branch, date); expected and difference add up; never changed |
| `AuditLog` | IMPLEMENTED (Stage 10, `audit/0001`): timestamp, user (null only for a failed login), branch, action, object_type, object_id, description, reason, details (JSON), ip_address | append-only (model and queryset refuse changes) |
| `CustomerPaymentReversal` | IMPLEMENTED (Stage 10, `sales/0003`): payment (one-to-one), reason, created_by, created_at | reason not empty |
| `Employee` (**PENDING CONFIRMATION**) | Only if full employee records are needed | |

## Shared foundations
- A base abstract model with `created_at`, `updated_at`, `created_by`.
- A `reversal_of` self-reference on financial records.
- Head Office expenses: nullable branch or a flag - decide before building `Expense`.

## Rules for all models
1. `PROTECT` on foreign keys to financial data. Never `CASCADE` on money or stock.
2. Money: `DecimalField(max_digits=12, decimal_places=2)`.
3. Put must-never-break rules in database constraints, not only in Python.
4. Review every migration with `python manage.py sqlmigrate <app> <number>` before using it on real data.
