# Requirements

**Status columns:** *Req* = business status (CONFIRMED REQUIREMENT or PENDING CONFIRMATION). *Build* = implementation status (nothing is IMPLEMENTED yet; everything is PLANNED).
Source: the confirmed business requirements agreed with the client. Stage 1 is built (2026-12-08); Build cells say IMPLEMENTED only where code exists and a test covers it. Items not found in that source are in "Open questions".

## Branches
| ID | Requirement | Req | Build |
|---|---|---|---|
| BR-01 | 1 head branch and 2 sub-branches at launch | Confirmed | PLANNED |
| BR-02 | More branches can be added without code changes | Confirmed | IMPLEMENTED (admin; tested) |
| BR-03 | Each branch has separate inventory | Confirmed | IMPLEMENTED (`Stock` per branch; tested) |
| BR-04 | Owner sees all branches | Confirmed | IMPLEMENTED (branch list; tested) |
| BR-05 | Managers access their assigned branch(es) | Confirmed | IMPLEMENTED (main branch + `extra_branches`; tested) |
| BR-06 | Branch-to-branch stock transfer; receiver confirms before stock becomes available | Confirmed | IMPLEMENTED (Stage 4; pending/received/rejected/cancelled paths tested) |

## Users and permissions
| ID | Requirement | Req | Build |
|---|---|---|---|
| US-01 | Roles: Owner, Manager, Accountant, Salesman | Confirmed | IMPLEMENTED (`User.Role`) |
| US-02 | Owner and Manager have approval responsibilities | Confirmed | PLANNED |
| US-03 | Accountant prepares/enters financial data | Confirmed | PLANNED |
| US-04 | Manager verifies branch stock and balances | Confirmed | PLANNED |
| US-05 | Salesmen cannot edit or cancel saved sales | Confirmed | PLANNED (no sales yet) |
| US-06 | Sensitive operations limited to authorised users | Confirmed | PLANNED (the mechanism, `RoleRequiredMixin`, is IMPLEMENTED and tested) |

## Products and inventory
| ID | Requirement | Req | Build |
|---|---|---|---|
| PR-01 | Products and categories; models, units, quantity variations, prices | Confirmed | IMPLEMENTED (code, model, unit incl. metre/litre, buying/selling/minimum prices; tested). "Quantity variations" (e.g. 5 L vs 20 L) are separate products for now: PENDING CONFIRMATION |
| PR-02 | Branch-wise stock; opening stock entry | Confirmed | IMPLEMENTED (once per branch and product; tested) |
| PR-03 | Stock movement history | Confirmed | IMPLEMENTED (append-only `StockMovement`, history page; tested) |
| PR-04 | Purchases increase stock, sales decrease it | Confirmed | PLANNED (Stages 3 and 5; they will call `change_stock()`) |
| PR-05 | Manual adjustment needs a reason | Confirmed | IMPLEMENTED (service + database CHECK; tested) |
| PR-06 | Prevent negative stock | Confirmed | IMPLEMENTED (service + row lock + database CHECK; concurrency tested) |
| PR-07 | Serial number / warranty tracking | Not currently required | Not planned |

## Purchases and suppliers
| ID | Requirement | Req | Build |
|---|---|---|---|
| PU-01 | Supplier management, purchase records, history | Confirmed | IMPLEMENTED (Stage 3; tested) |
| PU-02 | Partial supplier payments and outstanding balances | Confirmed | IMPLEMENTED (company-wide balance, D-19; tested) |
| PU-03 | One balance per supplier for the whole company; any branch may pay it | Confirmed (owner, 2026-12-08) | IMPLEMENTED (D-19; tested) |

## Customers, sales, payments
| ID | Requirement | Req | Build |
|---|---|---|---|
| SA-01 | Shared customer database across branches; phone + address; search by phone | Confirmed | IMPLEMENTED (Stage 5; phone unique and normalised; search by phone or name; tested) |
| SA-02 | Unique invoice numbers | Confirmed | IMPLEMENTED (`<branch code>-000001` per branch, locked counter + unique; concurrency tested) |
| SA-03 | Sale records branch, salesman, customer, items, quantities, prices, discounts | Confirmed | IMPLEMENTED (Stage 5; tested) |
| SA-04 | Customer purchase history | Confirmed | IMPLEMENTED (customer account page: invoices and ledger) |
| SA-05 | Stock validated before a sale completes | Confirmed | IMPLEMENTED (same transaction as the sale; last-unit concurrency tested) |
| SA-06 | Two-copy receipt, printed only when requested. The customer copy (money receipt) is needed; the office copy is optional. Both print only when someone clicks Print (owner, 2026-12-08). Money received for an old due also gets a receipt (owner, 2026-12-08) | Confirmed | IMPLEMENTED (Stage 6, tested), D-24 |
| SA-07 | Every product has a fixed minimum price; a sale may not go below it | Confirmed (owner, 2026-12-08) | IMPLEMENTED (line and invoice discounts checked; tested), D-18 |
| SA-08 | Free items: any salesman may give an item free; stock goes down; the receipt shows the normal price and a discount of the same amount; no reason required; no separate report | Confirmed (owner, 2026-12-08) | IMPLEMENTED (invoice page and printed receipt; tested), D-20 |
| SA-09 | Discounts per item and per invoice, as a percentage or a fixed amount | Confirmed (owner, 2026-12-08; percent-or-amount reading to confirm) | IMPLEMENTED (tested), D-22 |
| SA-10 | Walk-in sale without a customer, paid in full | Confirmed (owner, 2026-12-08) | IMPLEMENTED (tested) |
| PA-01 | Methods: Cash, bKash, Nagad, Rocket, Bank, Card | Confirmed | IMPLEMENTED (`common.choices.PaymentMethod`) |
| PA-02 | Several payment methods in one sale | Confirmed | IMPLEMENTED (tested) |
| PA-03 | Partial payments; customer due and advance | Confirmed | IMPLEMENTED (tested) |
| PA-04 | One payment allocated across several invoices | Confirmed | IMPLEMENTED (oldest invoice first; tested) |
| PA-05 | Advance applied to future purchases | Confirmed | IMPLEMENTED (automatic on the next sale at that branch; tested) |
| PA-06 | Each branch keeps its own customer due | Confirmed | IMPLEMENTED (ledger per customer and branch; tested) |
| PA-07 | Old branch dues payable only at the branch that owns the due | Confirmed | IMPLEMENTED (a payment only pays that branch's invoices; tested) |
| PA-08 | Proper transaction ledger | Confirmed | IMPLEMENTED (`CustomerLedgerEntry`, append-only; worked example tested) |

## Returns and exchanges
| ID | Requirement | Req | Build |
|---|---|---|---|
| RE-01 | Customer returns; product exchanges | Confirmed | IMPLEMENTED (Stage 7, tested), D-25 |
| RE-02 | Returned products automatically return to stock (damaged items are recorded, not restocked; owner, 2026-12-08) | Confirmed | IMPLEMENTED (Stage 7, tested) |
| RE-03 | Dearer replacement: customer pays the difference | Confirmed | IMPLEMENTED (exchange = return kept as credit + new sale, D-25) |
| RE-04 | Correct financial and inventory records | Confirmed | IMPLEMENTED (Stage 7, tested) |

## Expenses and accounting
| ID | Requirement | Req | Build |
|---|---|---|---|
| EX-01 | Expense categories: rent, salary/bonus, utilities, transport, marketing, supplies, maintenance, misc | Confirmed | IMPLEMENTED (Stage 8; more in the admin) |
| EX-02 | Each expense: amount, category, date, branch, payment method, description | Confirmed | IMPLEMENTED (Stage 8, tested) |
| EX-03 | Branch expenses and Head Office expenses | Confirmed | IMPLEMENTED (Head Office = no branch, D-26) |
| EX-04 | Gross profit, net profit | Confirmed | PLANNED |
| EX-05 | Daily cash closing | Confirmed | IMPLEMENTED (Stage 8, tested), D-26 |
| EX-06 | Employee salary payments, each linked to an employee record (owner, 2026-12-08) | Confirmed | IMPLEMENTED (Stage 8, tested); no automatic payroll |
| EX-07 | Balance Sheet | Deferred | Not planned for MVP |
| EX-08 | VAT | **Resolved 2026-12-08:** VAT is included in product prices; no separate VAT line | IMPLEMENTED (receipts say "VAT included"), D-21 |

## Reports
| ID | Requirement | Req | Build |
|---|---|---|---|
| RP-01 | Owner: consolidated and per-branch reports | Confirmed | IMPLEMENTED for sales and profit (Stage 9, tested) |
| RP-02 | Sales, purchases, inventory, transfers, customer dues/advances, expenses, payment methods, gross/net profit, salary payments, cash closing, returns/exchanges | Confirmed | Partly IMPLEMENTED (Stage 9): sales, returns, payment methods, gross/net profit, expenses by category. Others are on their own pages; dedicated reports PLANNED (after launch) |
| RP-03 | Daily, monthly, yearly | Confirmed | IMPLEMENTED (any date range, per day, month or year) |

## Security and reliability
| ID | Requirement | Req | Build |
|---|---|---|---|
| SE-01 | Audit log for important actions | Confirmed | PLANNED |
| SE-02 | No silent edit/delete of financial records; reversals need a reason | Confirmed | PLANNED |
| SE-03 | Automated daily backups; tested restore | Confirmed | PLANNED |
| SE-04 | Secure login and role permissions | Confirmed | IMPLEMENTED for Stage 1 pages (tested) |
| SE-05 | Owner remote access | Confirmed | PLANNED (needs deployment) |

## Non-functional
| ID | Requirement | Build |
|---|---|---|
| NF-01 | Modular monolith, readable code, tests | PLANNED |
| NF-02 | Environment-based configuration, no hardcoded paths/IPs/credentials | IMPLEMENTED (`config/env.py`, `.env.example`) |
| NF-03 | PostgreSQL in production | IMPLEMENTED (used in development and tests too) |
| NF-04 | Tailwind CSS, responsive UI | IMPLEMENTED (Tailwind v4; pages checked at desktop width) |

## Design points to settle before coding
| # | Point | Why it matters |
|---|---|---|
| C-1 | "Managers access assigned branches" (plural): one branch per user, or several? | A single `User.branch` field cannot express several. Decide before the first migration; changing later is costly. **Resolved 2026-12-08 by the owner: several.** Main `branch` plus `extra_branches` for Managers (`DECISIONS.md` D-16). |
| C-2 | PostgreSQL in production | Use PostgreSQL in development too, so stock locking behaves as in production (`DECISIONS.md` D-06). **Resolved 2026-12-08.** |
| C-3 | Tailwind CSS vs plain CSS | **Resolved:** Tailwind CSS (owner's technology list). Add it before building many pages (`DECISIONS.md` D-10). |
| C-4 | Django's default `createsuperuser` skips model validation and gives the default role | Provide a safe way to create the first Owner (`PERMISSIONS.md`). Found while prototyping Stage 1. **IMPLEMENTED 2026-12-08:** `accounts.models.AppUserManager` makes `createsuperuser` create an Owner, and the database constraint `non_owner_must_have_branch` rejects any non-owner without a branch. |
| C-5 | `DEBUG` and `SECRET_KEY` fallbacks | Production must fail to start if they are missing (`SECURITY_GUIDE.md`). **Resolved 2026-12-08:** DEBUG defaults to off; no fallback secret key. |
| C-6 | Which tables carry a `branch` | Data that belongs to one branch (stock, sales, payments, ledger lines, expenses, cash closings, transfers) has a `branch` foreign key. Shared master data has no branch: `Category`, `Product`, `Customer`, `Supplier`. **Resolved 2026-12-08:** supplier balances are company-wide (D-19); purchases and payments still record their branch. |
| C-7 | Where "in transit" stock lives during a transfer | `Stock` holds only per-branch quantities. **Resolved (Stage 4):** in-transit = items of pending `StockTransfer` rows; no extra stock table. |
| C-8 | Invoice numbers without duplicates | `<branch code>-<running number>` needs a per-branch counter row locked with `select_for_update()` inside the sale transaction, plus `unique=True` as the last guard. **Resolved (Stage 5):** `InvoiceCounter` per branch, locked; `Sale.invoice_no` unique. |
| C-9 | "Allocations never exceed the payment" | A database constraint cannot sum several rows; enforce it in the payment service (inside the transaction) and test it. **IMPLEMENTED (Stage 5):** allocations are made only from a payment's unallocated part, under a lock on the customer row; tested. |
| C-10 | Head Office expenses | **Resolved (Stage 8):** nullable `branch`, null = Head Office (owner, 2026-12-08). |

## Open questions for the client (PENDING CONFIRMATION)
1. **VAT:** Resolved 2026-12-08: included in product prices (D-21).
2. **Cost method for profit:** Resolved 2026-12-08: latest purchase price (D-21).
3. **Discounts:** Resolved 2026-12-08: per item and per invoice, percent or fixed amount (D-22). No limit by role (owner, 2026-12-08).
4. **Payment allocation:** automatic oldest-invoice-first is built (default); should the user be able to choose?
5. **Exchange where the new item is cheaper:** Resolved 2026-12-08: the salesman chooses each time, give the money back or keep it as credit; credit pays dues at that branch first (D-25).
6. **Returns:** Resolved 2026-12-08: each item is "back to stock" or "damaged" (recorded, not sellable); only at the branch of the sale; a salesman's return needs Owner/Manager approval; no time limit; value = what the customer paid (D-25).
7. **Employees:** Resolved 2026-12-08: each salary has an employee record (`Employee`); salary/bonus expenses link to it. Automatic payroll is not built.
8. **Cash closing:** Resolved 2026-12-08: opening cash = previous counted cash; Owner, Manager, Accountant or Salesman of the branch closes the day; no approval of expenses.
9. ~~**Manager scope:** one branch or several?~~ **Answered 2026-12-08: several** (D-16).
10. **Launch date:** not recorded anywhere; the roadmap uses relative weeks until it is fixed.
11. **Quantities:** Resolved 2026-12-08: pipes by the metre, tanks in litres; decimal quantities added (D-17). Still open: is a tank *sold* by the litre, or sold as one piece whose size is in litres? "Quantity variations" in PR-01: separate products (current), or variants of one product?
12. **Who sees buying prices:** Resolved 2026-12-08: everyone.
13. **Minimum price** (D-18): may an Owner or Manager override it on one sale?
14. **Supplier advance:** paying a supplier more than we owe is refused for now. Is advance payment to suppliers needed?
15. **VAT on purchases:** not recorded yet (see question 1).
16. **Walk-in sales:** Resolved 2026-12-08: allowed without a customer, paid in full.
17. **Customer phone:** Resolved 2026-12-08: one customer per phone number.
