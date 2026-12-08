# Apec Water ERP - Stage 1 (foundation)

Branches, users with roles, login and a dashboard.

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
       python manage.py seed_demo          # demo branches + users (development only)
       python manage.py runserver

Open http://127.0.0.1:8000/ - demo users (owner, manager_hb, accountant_hb, salesman_hb,
salesman_sb1, salesman_sb2) all use the DEMO password printed by seed_demo. Never use it in production.

All settings come from environment variables (or `.env` in development). See `.env.example`.

## Folder layout
    config/        settings (read from environment), root URLs, env.py helper
    accounts/      User (role, branch), RoleRequiredMixin, seed_demo command
    branches/      Branch, visible_to(user) filter, branch list page
    dashboard/     home page after login (reads only)
    templates/     HTML pages (templates/<app>/<page>.html)
    static/        CSS
    docs/          requirements, architecture, security, development, deployment
    CLAUDE.md      working rules for AI assistants and developers (read first)

## Test it
    python manage.py test              # needs PostgreSQL; the DB user needs CREATEDB

## Rules built in
- Exactly one head branch (enforced by the database). Any number of sub-branches.
- Every user except the Owner must belong to a branch.
- Owner sees all branches; Manager sees only their own; Salesman/Accountant cannot open the branch list.
