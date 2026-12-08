# Permissions

Status: the three-step mechanism below is IMPLEMENTED and tested for Stage 1 pages. The matrix is PLANNED.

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
| Transfers: create | C | C own | - | - |
| Transfers: confirm receipt | A | A own (receiving branch) | - | - |
| Sales: create | C | C | - | C |
| Sales: edit / cancel | R | R own | - | **never** |
| Customer payments | C | C | C | C (at sale) |
| Returns / exchanges | C R | C R own | - | C (needs approval) |
| Expenses | C A | A own | C | - |
| Cash closing | A | C A own | C | - |
| Reports | V all branches | V own | V own | own daily sales only |
| Audit log | V | V own | - | - |

## Pitfalls to avoid (found while prototyping Stage 1; the prototype was discarded)
- Django's default `createsuperuser` creates a user with the **default role** and runs no model validation. In the prototype this produced an admin with role Salesman and no branch, who got 403 on Owner pages. **Fixed 2026-12-08:** `createsuperuser` now creates an Owner, and the database rejects a non-owner without a branch.
- A manager with no branch sees an empty list, not an error: validate that branch is set.
- Deleting a branch with users must be blocked (`PROTECT`); deactivate instead.

## Rules for developers
1. Every view declares its allowed roles explicitly. No view is "open by accident".
2. Every non-owner query is filtered by the user's branch.
3. Check permissions in the **service** as well as the view for sensitive actions (reversal, adjustment).
4. Add a test per role per sensitive page: allowed = 200, others = 403, anonymous = redirect to login.
