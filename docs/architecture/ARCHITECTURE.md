# Architecture

Status: the layers and branch-scoping pattern below are IMPLEMENTED for Stage 1 (`accounts`, `branches`, `dashboard`); later modules are PLANNED.

## Style: modular monolith (CONFIRMED REQUIREMENT)
One Django project, deployed as one application, split into small Django apps with clear jobs. No microservices, queues or extra services. One codebase, one database, one log: easy to debug.

## Layers
| Layer | Job |
|---|---|
| Settings (`config/settings.py`) | Configuration, all read from environment variables |
| URLs | Map addresses to views |
| Views | Thin: check permission, call a service, render a template |
| Services (`services.py` in each app) | Business actions that change several tables (complete a sale, confirm a transfer) |
| Models | Tables, constraints, simple rules about one record |
| Templates / static | Server-rendered HTML and CSS |

```mermaid
flowchart LR
    Browser --> URLs --> Views --> Services --> Models --> DB[(PostgreSQL)]
    Views --> Templates
    Views --> Perm[Role and branch checks]
```

## Module dependencies
```mermaid
flowchart TD
    subgraph Foundation
      branches
      accounts
    end
    inventory --> branches
    purchasing --> inventory
    transfers --> inventory
    customers --> branches
    sales --> inventory
    sales --> customers
    payments --> customers
    sales --> payments
    returns --> sales
    expenses --> branches
    reports --> sales
    reports --> expenses
    reports --> inventory
    audit -.records events from.-> sales
    audit -.-> inventory
```
Arrows point from the module that *uses* to the module that is *used*. Foundation modules never import business modules.

## Branch scoping (the most important pattern)
Every table holding branch data carries a `branch` foreign key, and every query a non-owner runs **must** be filtered by their branch. Shared master data (products, categories, customers, suppliers) has no branch (`REQUIREMENTS.md` C-6). Write this filter once as a queryset method, like `Branch.objects.visible_to(user)` in `branches/models.py`, and reuse it; forgetting it in one view would leak another branch's data. Test it for every module.

## Cross-cutting rules
- **Transactions:** every multi-table action runs in `transaction.atomic()`.
- **Concurrency:** lock stock rows (`select_for_update()`) when checking and reducing stock.
- **Configuration:** from environment variables only; no hardcoded paths, IPs or credentials.
- **Time:** timezone-aware, `Asia/Dhaka`.
- **Money:** `Decimal` only.
- **Frontend:** Django Templates; Tailwind CSS v4 (`DECISIONS.md` D-10, IMPLEMENTED in Stage 2).

## Planned URL areas
`/` dashboard, `/branches/`, `/inventory/`, `/purchases/`, `/transfers/`, `/customers/`, `/sales/`, `/returns/`, `/expenses/`, `/reports/`, `/audit/`, `/accounts/` (login, logout, password change), `/admin/` (restricted).
