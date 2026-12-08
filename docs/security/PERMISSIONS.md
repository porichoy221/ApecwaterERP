# Permissions

Status: the three-step mechanism below is IMPLEMENTED and tested for Stage 1 and Stage 2 pages. The matrix rows "Products and prices", "Stock view" and "Opening stock / adjustment" are IMPLEMENTED (with the Stage 2 note below); the rest are PLANNED.

## Mechanism (IMPLEMENTED in Stage 1)
1. **Logged in?** Anonymous visitors go to the login page.
2. **Right role?** A reusable role check (mixin or decorator) returns **403** unless the user's role is in the view's allowed roles.
3. **Branch scoping:** every non-owner queryset is filtered by the user's branch.
Django admin (`/admin/`) is separate: `is_staff` / `is_superuser` control it, `role` controls the application pages. Give `is_staff` only to the Owner or a trusted technical person.

## Confirmed rules (CONFIRMED REQUIREMENT)
- Owner: all branches, consolidated and per branch.
- Manager: assigned branch(es) (main branch + extra branches); verifies stock and balances; approval responsibility.
- Accountant: prepares and enters financial data.
- Salesman: cannot edit or cancel saved sales.
- Sensitive operations only for authorised users.

## Proposed permission matrix (**PENDING CONFIRMATION** by the client)
Legend: V view, C create, A approve/confirm, R reverse (with reason), - none. "own" = own branch only; for a Manager, "own" means their main branch plus their extra branches (D-16).

| Function | Owner | Manager | Accountant | Salesman |
|---|---|---|---|---|
| Branches and users | V C | V own | - | - |
| Products and prices | V C | V C | V | V |
| Stock view | V all | V own | V own | V own |
| Opening stock / adjustment (reason required) | C A | C A own | C (needs approval) | - |
| Purchases, supplier payments | V C A | V C own | C | - |
| Transfers: create, cancel (sending branch) | C | C own | - (view own) | C own (owner, 2026-12-08) |
| Transfers: receive, reject (receiving branch) | A | A own | - (view own) | A own (owner, 2026-12-08) |
| Transfers: change a decided status back (D-33), with reason | A | A own (branch holding the goods) | - | - |
| Sales: create | C | C | - | C |
| Sales: edit / cancel | R | R own | - | **never** |
| Customer payments | C | C | C | C (at sale) |
| Returns / exchanges | C R | C R own | - | C (needs approval) |
| Expenses | C A | A own | C | - |
| Cash closing | A | C A own | C | - |
| Reports | V all branches | V own | V own | own daily sales only |
| Audit log | V | V own | - | - |

## Stage 2 as built (IMPLEMENTED, tested)
| Page / action | Owner | Manager | Accountant | Salesman |
|---|---|---|---|---|
| Products list with buying, selling and minimum price | all | all | all | all |
| New/edit product and category | yes | yes | 403 | 403 |
| Stock and stock history | all branches | own branches (main + extra) | own branch | own branch |
| Opening stock, adjustment | any branch | own branches only | 403 | 403 |

- Role groups: `User.CATALOGUE_EDIT_ROLES`, `User.STOCK_CHANGE_ROLES`. The stock service checks role **and** branch again (`check_can_change_stock`).
- **Differs from the proposed matrix (confirmed by the owner 2026-12-08):** Accountants only view stock; there is no approval workflow yet. Everyone sees buying prices (owner decision).

## Stage 3 as built (IMPLEMENTED, tested)
| Page / action | Owner | Manager | Accountant | Salesman |
|---|---|---|---|---|
| Suppliers, purchases, supplier ledger (view) | all | all (company-wide, D-19) | all (company-wide) | 403 |
| New/edit supplier | yes | yes | yes | 403 |
| New purchase, pay supplier | any branch | own branches | own branch | 403 |
| Reverse purchase or payment (reason required) | any branch | own branches | 403 | 403 |

- Role groups: `User.PURCHASE_ROLES`, `User.REVERSAL_ROLES`; the services check role and branch again.
- **Differs from the proposed matrix:** "A" (approve) for purchases has no workflow yet; the Owner sees everything and can reverse.

## Stage 4 as built (IMPLEMENTED, tested)
| Page / action | Owner | Manager | Accountant | Salesman |
|---|---|---|---|---|
| Transfers list and detail | all | sent from or to own branches | own branch | own branch |
| Send; cancel (reason) | any branch | from own branches | 403 | from own branch |
| Receive; reject (reason) | any branch | at own branches | 403 | at own branch |

- Role group `User.TRANSFER_ROLES`; the services check role and the right branch side again. A transfer of another branch returns 404.

## Stage 5 as built (IMPLEMENTED, tested)
| Page / action | Owner | Manager | Accountant | Salesman |
|---|---|---|---|---|
| Sales list, invoice | all | own branches | own branch | own branch |
| New sale (incl. discounts and free items) | any branch | own branches | 403 | own branch |
| Customers list, customer account (balances of own branches) | all | own branches | own branch | own branch |
| New/edit customer, receive payment | any branch | own branches | own branch | own branch |

- Role groups: `User.SALES_ROLES`, `User.PAYMENT_ROLES`; services check role and branch again. A sale of another branch returns 404.
- Salesmen cannot edit or cancel a saved sale (no edit page exists; rows are append-only). Reversal/returns are Stages 7 and 10.
- No discount limit by role (owner, 2026-12-08); the minimum price still applies.

## Stage 6 as built (IMPLEMENTED, tested)
| Page | Owner | Manager | Accountant | Salesman |
|---|---|---|---|---|
| Customer receipt and office copy of an invoice | all | own branches | own branch | own branch |
| Receipt for a due payment (customer and office copy) | all | own branches | own branch | own branch |

- Same rule as the invoice page: anyone who can see the invoice can print it. An invoice or payment of another branch returns 404, and so does an unknown copy name.

## Stage 7 as built (IMPLEMENTED, tested)
| Page / action | Owner | Manager | Accountant | Salesman |
|---|---|---|---|---|
| Returns list, return page, return receipt | all | own branches | own branch | own branch |
| Enter a return (at the sale's branch) | any branch, approved at once | own branches, approved at once | 403 | own branch, **waits for approval** |
| Approve or reject a waiting return (reason required to reject) | any branch | own branches | 403 | 403 |

- Owner answer 2026-12-08: a salesman's return needs Owner/Manager approval. Services check role and branch again (`check_can_request_return`, `check_can_approve_return`).

## Stage 8 as built (IMPLEMENTED, tested)
| Page / action | Owner | Manager | Accountant | Salesman |
|---|---|---|---|---|
| Expenses: view, enter (counts at once) | all | own branches | own branch | 403 |
| Head Office expenses and employees | yes | if they can see the head branch | if at the head branch | 403 |
| Reverse an expense (reason) | any | own branches | 403 | 403 |
| Employees: view, add, edit | all | own branches | own branch | 403 |
| Cash closing: view, close the day | all | own branches | own branch | own branch |

- Owner answers 2026-12-08: no expense approval; salesmen may close the day. Services check role and branch again.

## Stage 9 as built (IMPLEMENTED, tested)
| Page | Owner | Manager | Accountant | Salesman |
|---|---|---|---|---|
| Sales report (per day/month/year, money by method) | all branches, one or all | own branches | own branch | own sales only, per day, no cost or profit |
| Profit report (gross, expenses, net) | all branches (+ Head Office expenses) | own branches | own branch | 403 |

## Stage 10 as built (IMPLEMENTED, tested)
| Page / action | Owner | Manager | Accountant | Salesman |
|---|---|---|---|---|
| Reverse a sale or a customer payment (reason) | any branch | own branches | 403 | 403 |
| Audit log page | all entries | entries of own branches | 403 | 403 |

## Pitfalls to avoid (found while prototyping Stage 1; the prototype was discarded)
- Django's default `createsuperuser` creates a user with the **default role** and runs no model validation. In the prototype this produced an admin with role Salesman and no branch, who got 403 on Owner pages. **Fixed 2026-12-08:** `createsuperuser` now creates an Owner, and the database rejects a non-owner without a branch.
- A manager with no branch sees an empty list, not an error: validate that branch is set.
- Deleting a branch with users must be blocked (`PROTECT`); deactivate instead.

## Rules for developers
1. Every view declares its allowed roles explicitly. No view is "open by accident".
2. Every non-owner query is filtered by the user's branch.
3. Check permissions in the **service** as well as the view for sensitive actions (reversal, adjustment).
4. Add a test per role per sensitive page: allowed = 200, others = 403, anonymous = redirect to login.
