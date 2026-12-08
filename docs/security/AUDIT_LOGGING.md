# Audit Logging

**Status: IMPLEMENTED (Stage 10, 2026-12-08, app `audit`, tested; D-28).**

## What is logged now (action codes)
- **Sales:** `sale.created`, `sale.reversed`, `receipt.opened` (the server sees a receipt opened for printing, not the printout).
- **Payments:** `payment.received`, `payment.reversed`.
- **Returns:** `return.created`, `return.approved`, `return.rejected`. Approval details include the money applied, refunded and credited.
- **Stock:** `stock.opening`, `stock.adjusted` (with reason).
- **Transfers:** `transfer.sent`, `transfer.received`, `transfer.rejected`, `transfer.cancelled`.
- **Purchases:** `purchase.created`, `purchase.reversed`, `supplier_payment.created`, `supplier_payment.reversed`.
- **Expenses:** `expense.created`, `expense.reversed`; **cash:** `cash.closed`.
- **Master data:** `product.created`, `product.changed` (old and new values, including prices).
- **Access:** `user.login`, `user.login_failed` (username and IP only, never the password). Behind Nginx the IP comes from the `X-Real-IP` header, only when `DJANGO_BEHIND_PROXY=1` (Stage 11).

**Not logged yet:** user role or branch changes, and branch edits. These are made in the Django admin, which keeps its own history. Payment allocations and advances applied are part of `sale.created` and `payment.received`, not separate entries.

Note: Django admin has its own built-in history, but it records only changes made *through `/admin/`*, not changes made in the application pages, so it is not enough.

## Goal (CONFIRMED REQUIREMENT)
Know who did what, when, and why, for every important action. No silent edits or deletes of financial records; reversals need a reason.

## What to log
| Area | Events |
|---|---|
| Sales | created, receipt opened for printing (the server cannot see the actual print), reversed/cancelled |
| Payments and ledger | payment received, allocation, advance applied, reversal |
| Stock | manual adjustment, transfer sent / received / rejected, opening stock |
| Purchases | created, supplier payment, reversal |
| Returns/exchanges | created, reversed |
| Expenses and cash closing | created, approved, reversed, closing difference |
| Users and access | login success/failure, role or branch change, user deactivated |
| Master data | price change, product change, branch change |

## `AuditLog` model (IMPLEMENTED)
| Field | Meaning |
|---|---|
| `timestamp` | when (timezone-aware) |
| `user` | who (foreign key, PROTECT) |
| `branch` | which branch the action belongs to (nullable) |
| `action` | short code, e.g. `sale.reversed` |
| `object_type`, `object_id` | which record |
| `reason` | mandatory for reversals and adjustments |
| `before`, `after` | JSON snapshot of changed values (no passwords or secrets) |
| `ip_address` | optional |

Rules: append-only (no update, no delete, not editable in admin); written inside the **same transaction** as the action, so an action cannot succeed without its log entry; written through one function (for example `audit.record(...)`), never by creating rows by hand.

## Reversal pattern
```mermaid
flowchart LR
    A[Original record stays] --> B[Authorised user chooses Reverse and writes a reason]
    B --> C[New record cancels the original: reversal_of points to it]
    C --> D[Stock and ledger effects are undone by new lines]
    D --> E[Audit entry saved]
```
The original is never changed or removed, so reports can always show what happened.

## Viewing
Owner sees all branches, Manager their own (`PERMISSIONS.md`). Provide filters by date, user, action, branch.

## Retention
Keep audit entries for the life of the business records. Include them in backups.

## Testing
For each logged action, a test checks that the entry exists, has the correct user and reason, and that a failed action leaves no entry.
