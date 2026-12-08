# APEC Water ERP - Project Overview

## What this is
A web-based, multi-branch business management system for **APEC Water Technology**, a water purification business in Bangladesh. One system for stock, purchases, sales, customer dues, returns, expenses, profit and reports.

## Status: Stages 1 to 11 implemented (2026-12-08)
Stages 1 to 11 of `DEVELOPMENT_ROADMAP.md` exist and their tests pass: branches and users, stock, purchases, transfers, sales and dues, returns, expenses and cash closing, reports, the audit log, and the server and backup files (Stage 11, tested on a test machine, not yet on a real server). Stage 12 (training and acceptance with real data) is PLANNED. Update the status labels as stages are built.

| Label | Meaning |
|---|---|
| **IMPLEMENTED** | Exists in the source code and was verified |
| **PLANNED** | Required, not built yet |
| **CONFIRMED REQUIREMENT** | Approved business requirement |
| **PENDING CONFIRMATION** | The client must still decide |
| **DECIDED** | A technical decision made but not yet built (`DECISIONS.md`) |

Rule: never mark something IMPLEMENTED unless you have run it.

## Technology (CONFIRMED REQUIREMENT)
Python, Django, PostgreSQL (production), Django Templates, Tailwind CSS (see `DECISIONS.md` D-10), responsive web app. Modular monolith.

## Business scope (summary)
- 1 head branch + 2 sub-branches now; more can be added without code changes. Each branch has **separate stock**; branches transfer stock and the receiver must confirm.
- 4 roles: Owner, Manager, Accountant, Salesman.
- Sales with a shared customer database, due/advance **per branch**, six payment methods (Cash, bKash, Nagad, Rocket, Bank, Card), optional two-copy receipt.
- Returns and exchanges, expenses, gross/net profit, daily cash closing.
- Daily, monthly, yearly reports, consolidated or per branch.
- Audit log, no silent deletion of financial records, daily backups with a tested restore.
- Deferred: Balance Sheet. Not currently required: serial number / warranty tracking.
- VAT is in scope; rates and workflow are PENDING CONFIRMATION from the client's accountant.

## Where to read next
| If you want to... | Read |
|---|---|
| See every requirement and open question | `REQUIREMENTS.md` |
| Know exactly how money, stock and dues must behave | `BUSINESS_RULES.md` |
| Know what to build, in what order | `DEVELOPMENT_ROADMAP.md` |
| Understand the planned code structure | `../architecture/ARCHITECTURE.md`, `MODULE_GUIDE.md` |
| Work with Claude Code on this project | root `CLAUDE.md` |
