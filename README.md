# Apec Water ERP - Stage 1 (foundation)

Branches, users with roles, login and a dashboard.

## Run it
    python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    python manage.py migrate
    python manage.py seed_demo          # demo branches + users (development only)
    python manage.py createsuperuser    # optional: your own admin login
    python manage.py runserver
Open http://127.0.0.1:8000/ - demo users (owner, manager_hb, accountant_hb, salesman_hb,
salesman_sb1, salesman_sb2) all use the DEMO password printed by seed_demo. Never use it in production.

## Test it
    python manage.py test

## Rules built in
- Exactly one head branch (enforced by the database). Any number of sub-branches.
- Every user except the Owner must belong to a branch.
- Owner sees all branches; Manager sees only their own; Salesman/Accountant cannot open the branch list.
