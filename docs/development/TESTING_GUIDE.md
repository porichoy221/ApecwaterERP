# Testing Guide

**Status:** 195 tests exist and pass on PostgreSQL 16 (2026-12-08): `accounts/tests.py`, `branches/tests.py`, `dashboard/tests.py`, `inventory/tests/`, `purchasing/tests/`, `transfers/tests/` and `sales/tests/`.

## Commands
```
python manage.py test                                    # everything
python manage.py test branches                           # one app
python manage.py test branches.tests.SomeClass.test_name # one test
```
Tests need PostgreSQL and a database user with permission to create databases (`CREATEDB`), because Django creates and deletes a temporary test database each run.

**Automatic testing (CI):** `.github/workflows/tests.yml` runs `check`, a missing-migrations check and the full test suite on PostgreSQL 16 for every push and pull request on GitHub. A red X next to a commit means something failed; open it to see which test.

Django builds a temporary empty database per run, so tests never touch real or demo data. Run tests against PostgreSQL (the production database); row-locking and concurrency behave differently on SQLite.

## Stage 1 tests (all IMPLEMENTED)
| Test | Protects |
|---|---|
| Second head branch is rejected by the database | one head branch |
| Several sub-branches are allowed | adding branches |
| Non-owner without a branch fails validation | user rule |
| Owner without a branch is valid | user rule |
| Anonymous user is redirected to login | access |
| Owner sees all branches; manager sees only own | branch scoping |
| Salesman gets 403 on the branch list | role check |
| Login redirects to the dashboard | authentication |
| First-Owner creation gives role Owner (IMPLEMENTED) | pitfall in `PERMISSIONS.md` |
| Database rejects a non-owner without a branch (IMPLEMENTED) | user rule |
| `seed_demo` refuses to run when `DEBUG` is off (IMPLEMENTED) | no demo data in production |

## Stage 2 tests (all IMPLEMENTED, `inventory/tests/`)
| Test | Protects |
|---|---|
| Database rejects negative stock, a second stock row, negative prices, duplicate product code | stock and catalogue rules |
| Second opening stock for the same branch+product rejected (database and service) | opening once |
| Adjustment without a reason rejected (database and service) | PR-05 |
| Movement cannot be edited, deleted, bulk-updated or bulk-deleted | append-only history |
| Removing more than available is rejected and saves nothing | PR-06 |
| Stock equals the sum of its movements | consistency |
| Stock is separate per branch | BR-03 |
| Only Owner/Manager change stock; Manager only at own (and extra) branches | permissions |
| Two threads take the last unit at once: exactly one succeeds (`TransactionTestCase`) | row lock |
| Each role on each page (200/403/login) | permissions |
| A salesman sees only own branch stock, even with `?branch=` of another | branch isolation |
| Forms show friendly errors; product prices saved as exact Decimals | UI and money |
| Pipe stock changes by 2.5 / 12.75 metres; half a piece, 3 decimals and `float` are refused | decimal quantities |
| Minimum price required, not above selling price (form and database) | D-18 |
| Every role sees buying, selling and minimum price | owner decision |

## Stage 3 tests (all IMPLEMENTED, `purchasing/tests/`)
| Test | Protects |
|---|---|
| Purchase raises its own branch's stock and the supplier balance; exact Decimal totals | PU-01, BR-03 |
| "Paid now" lowers the balance; needs a method; overpaying saves nothing | PU-02 |
| Empty purchase, duplicate product, half a piece, zero total, float cost, inactive supplier refused | validation |
| Partial payments; any branch pays the company-wide balance; overpayment refused | D-19 |
| Ledger lines match a worked example (1500, -500, 1500, -2500 -> 0) | ledger math |
| Purchase reversal removes stock and debt; needs a reason; only once; refused if goods are gone | reversals |
| Payment reversal restores the debt | reversals |
| Role and branch checks in services and pages | permissions |
| Purchases, payments and ledger lines can't be edited or deleted; ledger sign/link CHECKs | append-only |
| Purchase form end to end (decimal metres, half-filled line, service error, other branch) | UI |

## Stage 4 tests (all IMPLEMENTED, `transfers/tests/`)
| Test | Protects |
|---|---|
| Send takes stock out; receiver gets nothing until it confirms | BR-06, in transit |
| Not enough stock saves nothing; same branch, empty, duplicate, half a piece refused | validation |
| Receive adds stock at the receiver; reject and cancel return it to the sender; reason required | pending/received/rejected/cancelled |
| A decided transfer cannot be decided again | one decision |
| Receive and cancel at the same moment (two threads): exactly one succeeds | row lock |
| Receive/reject only by the receiving side, cancel only by the sending side; Salesmen allowed, Accountants not | permissions |
| A round trip leaves the total stock unchanged | consistency |
| Another branch cannot see the transfer (404) | branch isolation |

## Stage 5 tests (all IMPLEMENTED, `sales/tests/`)
| Test | Protects |
|---|---|
| Totals with item and invoice discounts, percent and amount | D-22 |
| Price, item discount or invoice discount below the minimum refused; free items exempt and still reduce stock | D-18, D-20 |
| Not enough stock saves nothing (no sale, no ledger line, no invoice number used) | SA-05 |
| Invoice numbers run per branch; two simultaneous sales get different numbers | SA-02, C-8 |
| Unit cost = latest purchase price, else the reference price | D-21 |
| Unpaid part is a due at this branch only; several methods; overpayment = advance; walk-in must pay in full | PA-02, PA-03, PA-06 |
| Ledger worked example 5,000 -> 8,000 -> 6,000 -> -4,000, oldest invoice paid first | PA-04, PA-08 |
| Advance used automatically on the next sale, only at its own branch | PA-05 |
| A payment at another branch never pays this branch's old due | PA-07 |
| Balance = dues - advances; allocations never exceed the payment | consistency, C-9 |
| Two sales of the last unit at once: exactly one succeeds | concurrency |
| Roles and branch isolation on services and pages | permissions |
| Sales and ledger lines cannot be edited or deleted; database CHECKs | append-only |

## Stage 6 tests (all IMPLEMENTED, `sales/tests/test_views.py`, `ReceiptTests`)
| Test | Protects |
|---|---|
| Both copies open for every role at the invoice's branch and show the copy name and invoice number | SA-06 |
| The page prints only from the Print button (no automatic print) | D-24 |
| The invoice page links to both copies | SA-06 |
| Another branch and an unknown copy name get 404 | permissions |
| Free items, the received methods, paid and due are shown | D-20, SA-06 |
| Money split: part from an advance, part of today's payment kept for older dues or advance | PA-04, PA-05 |
| Due-payment receipt (`PaymentReceiptTests`): invoices paid, advance kept, balance; both copies; other branch, unknown copy and payments taken with a sale get 404; account page links | SA-06, D-24 |

## Stage 7 tests (all IMPLEMENTED, `sales/tests/test_returns.py`, `ReturnPageTests` in `test_views.py`)
| Test | Protects |
|---|---|
| Paid sale kept as credit: stock back, advance, used by the next sale (exchange) | RE-01, RE-02, RE-03 |
| Refund; unpaid invoice due lowered first; value above the due splits | D-25 |
| Credit pays other dues at the branch before becoming an advance | D-25, PA-04 |
| Invoice discount shared; a full return gives back exactly the total; free item worth 0 | D-25 |
| Damaged items not restocked | D-25 |
| Walk-in: refund; credit needs a customer | D-25 |
| Cannot return more than sold (waiting returns counted, rejected ones not); item from this invoice; whole pieces | RE-04 |
| Salesman return waits; only Owner/Manager of the branch decide; decided once; reject needs a reason | D-25, permissions |
| Only at the selling branch; not by accountants | D-25 |
| Database CHECKs: money adds up; return credit linked to its return | append-only, RE-04 |
| Two returns of the last unit at once: only one succeeds (fails without the sale row lock) | concurrency |
| Pages: approve flow, reject reason, errors shown, who can open, due shown on list/invoice/account | permissions, D-25 |

## Stage 8 tests (all IMPLEMENTED, `expenses/tests/test_expenses.py`)
| Test | Protects |
|---|---|
| Categories exist; salary needs an active employee of the same branch | EX-01, EX-06 |
| Every expense role enters; salesmen cannot; only own branches | permissions |
| Head Office expenses only for the Owner and head-branch staff | EX-03, D-26 |
| Amount, date and method checked; expenses never changed or deleted; reversal by Owner/Manager with a reason, once | rule 4 |
| Expected cash counts only this branch's cash since the last closing (sales, dues, refunds, expenses, supplier payments; reversals give cash back) | EX-05, D-26 |
| Opening = previous counted; first needs opening; one closing per day, in order, not in the future; closed day unchangeable; CHECKs | EX-05 |
| Pages: salesman closes the day but has no expense pages; accountant adds employee and pays salary; other branch hidden | permissions |

## Stage 9 tests (all IMPLEMENTED, `reports/tests/test_reports.py`)
| Test | Protects |
|---|---|
| Net sales = sum of invoice totals = ledger sale lines + walk-in totals; discounts; returns = return values | reconcile, D-27 |
| Cost of goods sold with free items, restocked and damaged returns; gross and net profit | BUSINESS_RULES 8 |
| Money received by method (return credits left out) and refunds by method | PA-01, D-27 |
| All branches, month grouping, empty period, reversed expenses left out, Head Office expenses only when asked | RP-01, RP-03 |
| Pages: owner sees all; salesman only own sales and no profit; manager/accountant only own branches; bad dates refused | permissions |

## Stage 10 tests (all IMPLEMENTED, `audit/tests/test_audit.py`)
| Test | Protects |
|---|---|
| Sale, payment, adjustment, transfer, expense, cash closing logged with user, branch and reason | AUDIT_LOGGING |
| A failed action leaves no entry; entries cannot be changed or deleted | AUDIT_LOGGING |
| Logins and failed logins (no password stored); product price change logged with old and new values | access, master data |
| Audit page: Owner sees all, Manager own branches, others 403 | permissions |
| Sale reversal: stock back, money settled, once; only Owner/Manager with a reason; refused while a return waits; page | D-28 |
| Payment reversal: invoices due again, advance gone, ledger +line, reports and cash closing net; rules; page | D-28 |

## Stage 11 tests (IMPLEMENTED)
| Test | Protects |
|---|---|
| `data_fingerprint` lists every table with rows, highest id and column totals; skips sessions; changes when data changes (`reports/tests/test_fingerprint.py`) | restore drill |
| Visitor IP in the audit log comes from Nginx's X-Real-IP only when `BEHIND_PROXY` is on; otherwise the header is ignored (`audit/tests/`) | audit trust |
| Restore drill (`deploy/restore_drill.sh`), run by hand: backup, restore into a new database, fingerprints match | backups (BACKUP_AND_RECOVERY.md) |
| A restored copy with one stock movement deleted gives a different fingerprint (checked by hand) | drill catches loss |
| `restore_db.sh` refuses an existing database (checked by hand) | no overwrite |
| With `DEBUG` off: Nginx + Gunicorn serve the login page and the CSS; `check --deploy` shows only W005/W021 (checked by hand) | deployment |

## New look, search and printing tests (IMPLEMENTED, `dashboard/tests.py`)
| Test | Protects |
|---|---|
| Dashboard numbers for owner (all), manager (own branch), salesman (own sales); transfers waiting for my branch | D-30, branch isolation |
| Search: exact invoice number opens it; finds customers, products, invoices; another branch's invoice stays hidden | D-30, rule 3 |
| "Print all" lists every row; Print button on reports, expenses, audit, customer page, returns | owner request |
| Chip tones, money format, icon names cannot point outside `static/icons/` | UI helpers |

## New customers and suppliers from sales and purchases (IMPLEMENTED, D-31)
| Test | Protects |
|---|---|
| New phone + name adds the customer with the sale (audited); due goes to the new customer | owner request |
| Existing phone keeps the existing customer unchanged; a name without a phone or a new phone without a name is refused | one customer per phone |
| A failed sale or purchase adds no customer or supplier | one transaction |
| New supplier typed on the purchase; the same name in other capitals reuses it; supplier needed, not both | owner request |
| Phone lookup answers found or not found | sale page |

## Returns and exchanges entry (IMPLEMENTED, D-32)
| Test | Protects |
|---|---|
| Exchange: approved return kept as credit, new-sale page opens for the same customer and branch, credit pays the new items, rest stays as credit | owner request |
| Salesman exchange waits; "Make exchange sale" appears after approval | approval rule |
| Walk-in exchange needs a name for a new phone, then adds the customer | D-31 |
| Exchange flag cannot be set on a refund (CHECK) | database |
| "New return / exchange" finds the invoice by number or phone; other branches and accountants are kept out | branch rule, roles |

## Changing a transfer's status later (IMPLEMENTED, D-33, `transfers/tests/test_status_change.py`)
| Test | Protects |
|---|---|
| Received by mistake, then rejected: stock goes back to the sender, history has every step, audit has the reason, stock = sum of movements | owner request, rule 4 |
| Cancelled, put back in transit, then received | owner request |
| Undo refused when the goods are gone; nothing changes | stock never negative |
| Who may change what (receiver, sender, Owner/Manager of the branch holding the goods; accountants never) | permissions |
| Reason required for corrections; history rows cannot be edited or deleted | audit |
| Change-status page and history on the transfer page | UI |

## What to test in every later stage
| Kind | Example |
|---|---|
| Constraint | duplicate invoice number rejected; stock below zero rejected by the database |
| Service (most important) | `complete_sale` with enough stock reduces stock and adds ledger lines; with short stock changes nothing |
| Calculation | the ledger example in `BUSINESS_RULES.md` section 5: 5,000 -> 8,000 -> 6,000 -> -4,000 |
| Atomicity | if one step fails, no partial sale remains |
| Permission | each role on each sensitive page |
| Branch isolation | branch A never sees branch B's sales, stock or dues |
| Reversal | undoes stock and ledger exactly, needs a reason, is audited |
| Reports | totals equal the sum of the underlying records on a small known dataset |
| Concurrency | two sales of the last unit: exactly one succeeds (PostgreSQL) |

## Pattern
```python
class SomethingTests(TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name='Head', code='HB', is_head=True)
        self.user = User.objects.create_user('u', password='x', role=User.Role.MANAGER, branch=self.branch)

    def test_rule(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('branch_list'))
        self.assertEqual(response.status_code, 200)
```
Create only the data the test needs; one behaviour per test; name the test after the rule.

## Habits
- Write the test first for a business rule; watch it fail; then implement.
- Run all tests before every commit.
- A bug found by hand becomes a test before it is fixed.
- Money tests use exact `Decimal` values.
- Only report "tests pass" after actually running them.
