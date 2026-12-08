# Testing Guide (PLANNED - no tests exist yet)

## Commands to use once the project exists
```
python manage.py test                                    # everything
python manage.py test branches                           # one app
python manage.py test branches.tests.SomeClass.test_name # one test
```
Django builds a temporary empty database per run, so tests never touch real or demo data. Run tests against PostgreSQL (the production database); row-locking and concurrency behave differently on SQLite.

## Stage 1 tests to write (these worked as a checklist in a discarded prototype)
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
| First-Owner creation gives role Owner | pitfall in `PERMISSIONS.md` |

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
