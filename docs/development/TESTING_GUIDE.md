# Testing Guide

**Status:** 17 tests exist and pass on PostgreSQL (2026-12-08): `branches/tests.py` and `accounts/tests.py`.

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
