# Development Roadmap

**Stage 1 is IMPLEMENTED (2026-12-08). Stage 2 is IMPLEMENTED (2026-12-08). Stage 3 is IMPLEMENTED (2026-12-08). Stage 4 is IMPLEMENTED (2026-12-08). Stage 5 is IMPLEMENTED (2026-12-08). Stage 6 is IMPLEMENTED (2026-12-08). Stage 7 is IMPLEMENTED (2026-12-08). Stage 8 is IMPLEMENTED (2026-12-08). Stage 9 is IMPLEMENTED (2026-12-08). Stage 10 is IMPLEMENTED (2026-12-08). Stage 11 is IMPLEMENTED on a test machine (2026-12-08): the server files, backups and a passed restore drill. It is waiting for the owner's review and for the hosting details to set up the real server.** **Launch date: PENDING CONFIRMATION** (not recorded). The plan below uses relative weeks from now, assuming one developer working steadily. Treat durations as estimates and re-plan after each stage.

## Principle
Ship a **stable MVP** first: the daily business loop (stock in, sell, collect money, see today's numbers) with the safety features that protect money. Everything else comes after launch.

## MVP (before launch)
| Stage | Content | Estimate | Done when |
|---|---|---|---|
| 1 | Project setup, `Branch`, custom `User` (role, branch), login, role permissions, dashboard, tests, PostgreSQL + environment config, safe first-Owner creation | 3-5 days | one head branch enforced; roles tested |
| 2 | Categories, products, per-branch stock, opening stock, stock movements, adjustment with reason | 1 week | stock can never go negative (tested) |
| 3 | Suppliers, purchases, supplier payments | 1 week | purchase raises stock, balance correct |
| 4 | Stock transfers with receiver confirmation | 3-4 days | pending/received/rejected paths tested |
| 5 | Customers (phone search), sales, invoice numbers, payment methods, customer ledger, due/advance, allocation | 2 weeks | ledger math tests pass |
| 6 | Optional two-copy receipt printing | 3 days | print on demand only |
| 7 | Returns and exchanges | 1 week | stock and ledger consistent |
| 8 | Expenses, daily cash closing | 1 week | closing matches test data |
| 9 | Reports: daily sales and profit first | 1 week | numbers reconcile with ledger |
| 10 | Audit log, reversal workflow | 1 week | every sensitive action logged |
| 11 | PostgreSQL, deployment, **automated backups and a tested restore** | 1 week | restore drill passed |
| 12 | Training, user acceptance with real client data | 3-5 days | client signs off |

Rough total: **11-13 weeks** for a single developer. If the launch date is earlier, cut scope using the order in "If time is short".

## After launch (weeks 1-4)
| Week | Work |
|---|---|
| 1 | Bug fixes from real use; performance of slow pages |
| 2 | Monthly and yearly reports, consolidated owner report |
| 3 | VAT (once the accountant confirms the rules), salary/employee features as confirmed |
| 4 | Tailwind UI polish (if chosen), usability fixes, documentation update |

## If time is short (cut from the bottom)
Keep: stock, sales, ledger, payments, cash closing, audit log, backups.
Defer first: yearly reports, VAT, receipt styling, employee features, UI polish.
Never defer: backups with a tested restore, audit log, negative-stock check.

## Lessons applied in Stage 1
1. Set the custom user model before the first migration.
2. Default `createsuperuser` gives the default role and skips validation; plan a safe way to create the Owner.
3. Read the database and secrets from the environment from day one; production must refuse to start without them.
4. Manager multi-branch (C-1): decided 2026-12-08, a Manager can have several branches (`User.extra_branches`, D-16).
5. Configure static files for production early.

## Every stage must include
Tests for its business rules, a CHANGELOG entry, updates to `DATABASE_DESIGN.md` and `MODULE_GUIDE.md`, and a manual check by the client's staff on demo data.
