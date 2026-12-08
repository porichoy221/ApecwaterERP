from io import StringIO

from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from .models import Branch


class BranchRulesTests(TestCase):
    def test_only_one_head_branch_allowed(self):
        Branch.objects.create(name='Head', code='HB', is_head=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Branch.objects.create(name='Second head', code='H2', is_head=True)

    def test_many_sub_branches_allowed(self):
        Branch.objects.create(name='Head', code='HB', is_head=True)
        for i in range(3):
            Branch.objects.create(name=f'Sub {i}', code=f'SB{i}')
        self.assertEqual(Branch.objects.count(), 4)


class UserRulesTests(TestCase):
    def setUp(self):
        self.hb = Branch.objects.create(name='Head', code='HB', is_head=True)

    def test_non_owner_needs_a_branch(self):
        u = User(username='s', role=User.Role.SALESMAN)
        with self.assertRaises(ValidationError):
            u.full_clean(exclude=['password'])

    def test_owner_needs_no_branch(self):
        u = User(username='o', role=User.Role.OWNER)
        u.full_clean(exclude=['password'])  # should not raise


class AccessTests(TestCase):
    def setUp(self):
        self.hb = Branch.objects.create(name='Head', code='HB', is_head=True)
        self.sb1 = Branch.objects.create(name='Sub 1', code='SB1')
        self.owner = User.objects.create_user('owner', password='x', role=User.Role.OWNER)
        self.mgr = User.objects.create_user('mgr', password='x', role=User.Role.MANAGER, branch=self.sb1)
        self.sales = User.objects.create_user('sales', password='x', role=User.Role.SALESMAN, branch=self.sb1)

    def test_dashboard_requires_login(self):
        r = self.client.get(reverse('dashboard'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_owner_sees_all_branches(self):
        self.client.force_login(self.owner)
        r = self.client.get(reverse('branch_list'))
        self.assertEqual(len(r.context['branches']), 2)

    def test_manager_sees_only_own_branch(self):
        self.client.force_login(self.mgr)
        r = self.client.get(reverse('branch_list'))
        self.assertEqual([b.code for b in r.context['branches']], ['SB1'])

    def test_salesman_cannot_open_branch_list(self):
        self.client.force_login(self.sales)
        self.assertEqual(self.client.get(reverse('branch_list')).status_code, 403)

    def test_login_works(self):
        r = self.client.post(reverse('login'), {'username': 'owner', 'password': 'x'})
        self.assertRedirects(r, reverse('dashboard'))


class SeedDemoSafetyTests(TestCase):
    @override_settings(DEBUG=False)
    def test_seed_demo_refuses_to_run_in_production(self):
        with self.assertRaises(CommandError):
            call_command('seed_demo', stdout=StringIO())
        self.assertFalse(User.objects.exists())

    @override_settings(DEBUG=True)
    def test_seed_demo_works_in_development(self):
        call_command('seed_demo', stdout=StringIO())
        self.assertEqual(User.objects.get(username='owner').role, User.Role.OWNER)
