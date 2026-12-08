# Apec Water ERP - Stages 1 to 10

Branches, users with roles, login and a dashboard (Stage 1); products, categories,
per-branch stock, opening stock, adjustments and stock history (Stage 2); suppliers,
purchases and supplier payments with a company-wide supplier balance (Stage 3); stock
transfers between branches with receiver confirmation (Stage 4); customers, sales,
invoices, payments, dues and advances (Stage 5); printable receipts, a customer copy
and an optional office copy, printed only when someone clicks Print (Stage 6); returns and exchanges, with Owner/Manager
approval for salesmen's returns (Stage 7); expenses, employees and salaries, and daily cash
closing (Stage 8); sales and profit reports (Stage 9); audit log and reversal of sales and payments (Stage 10).

## Run it
You need Python 3.12+ and PostgreSQL (16 or newer recommended).

1. Create a PostgreSQL user and database (once), for example in `psql`:

       CREATE ROLE apec LOGIN PASSWORD 'choose-a-password' CREATEDB;
       CREATE DATABASE apec_dev OWNER apec;

   `CREATEDB` lets Django create its temporary test database.

2. Set up the project:

       python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
       pip install -r requirements.txt
       cp .env.example .env        # then edit .env: secret key and DB_PASSWORD

3. Create the tables and start:

       python manage.py migrate
       python manage.py seed_demo            # demo branches + users (development only)
       python manage.py seed_demo_inventory  # demo products + opening stock (development only)
       python manage.py seed_demo_purchasing # demo suppliers (development only)
       python manage.py seed_demo_customers  # demo customers (development only)
       python manage.py runserver

Open http://127.0.0.1:8000/ - demo users (owner, manager_hb, accountant_hb, salesman_hb,
salesman_sb1, salesman_sb2) all use the DEMO password printed by seed_demo. Never use it in production.

All settings come from environment variables (or `.env` in development). See `.env.example`.

## Styling (Tailwind CSS)
Pages use [Tailwind CSS](https://tailwindcss.com) v4 (`docs/development/DECISIONS.md` D-10).
You write Tailwind class names in the templates; a build step turns them into one
small CSS file, `static/css/app.css`. That built file **is committed**, so the
server and the automatic tests need no build tool. You only rebuild after changing
classes in a template or in `tailwind/input.css`.

1. Download the **standalone CLI** once (no Node.js needed) from
   https://github.com/tailwindlabs/tailwindcss/releases/tag/v4.3.5 - pick the file for
   your computer (for example `tailwindcss-windows-x64.exe`, `tailwindcss-macos-arm64`,
   `tailwindcss-linux-x64`), put it in the project folder and rename it `tailwindcss`
   (`tailwindcss.exe` on Windows). It is ignored by Git.
2. Rebuild:

       ./tailwindcss -i tailwind/input.css -o static/css/app.css --minify

   While editing templates, add `--watch` to rebuild automatically on every save.
3. Commit the changed `static/css/app.css` together with the template change.

## Folder layout
    config/        settings (read from environment), root URLs, env.py helper
    accounts/      User (role, branch), RoleRequiredMixin, seed_demo command
    branches/      Branch, visible_to(user) filter, branch list page
    dashboard/     home page after login (reads only)
    inventory/     categories, products, stock, stock movements; services.py changes stock
    purchasing/    suppliers, purchases, supplier payments and ledger; services.py
    transfers/     stock transfers between branches; services.py
    customers/     shared customer records (search by phone)
    sales/         sales, invoices, customer payments, ledger, dues and advances; services.py
    common/        shared choices (payment methods); not an app
    deploy/        server files: Gunicorn/Nginx/systemd config, backup, restore and restore-drill scripts
    templates/     HTML pages (templates/<app>/<page>.html)
    tailwind/      Tailwind source file (input.css); the build writes static/css/app.css
    static/        built CSS (do not edit app.css by hand), shell.js, icons (Lucide, ISC) and the Inter font (OFL)
    docs/          requirements, architecture, security, development, deployment
    CLAUDE.md      working rules for AI assistants and developers (read first)

## Put it on a server
See `docs/deployment/DEPLOYMENT_GUIDE.md` (server setup with the files in `deploy/`) and `docs/security/BACKUP_AND_RECOVERY.md` (daily backups and the restore drill).

## Test it
    python manage.py test              # needs PostgreSQL; the DB user needs CREATEDB

## Rules built in
- Exactly one head branch (enforced by the database). Any number of sub-branches.
- Every user except the Owner must belong to a branch.
- Owner sees all branches; Manager sees only their own; Salesman/Accountant cannot open the branch list.
- Stock changes only through `inventory.services.change_stock()`: it locks the row, refuses to go
  below zero (the database refuses too) and records a movement that can never be edited or deleted.
- Opening stock once per branch and product; every adjustment needs a reason.
- A purchase raises stock and what we owe in one transaction. Supplier balance = sum of ledger lines
  (company-wide). Purchases and payments are never edited; Owner/Manager reverse them with a reason.
- A transfer takes stock out of the sender at once; it reaches the receiver only when the receiver
  confirms. Rejected or cancelled transfers return the goods to the sender.
- A sale saves the invoice, stock out, ledger and payments in one transaction. A customer's due or
  advance is the sum of their ledger lines per branch; payments pay the oldest invoice first.
