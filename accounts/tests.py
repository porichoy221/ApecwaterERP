from io import StringIO

from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings

from branches.models import Branch
from .models import User


class FirstOwnerCreationTests(TestCase):
    """`createsuperuser` must produce a working Owner, not a Salesman."""

    def test_create_superuser_gives_owner_role(self):
        user = User.objects.create_superuser('boss', 'boss@example.com', 'a-strong-pass-123')
        self.assertEqual(user.role, User.Role.OWNER)
        self.assertIsNone(user.branch)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_staff)

    def test_createsuperuser_command_gives_owner_role(self):
        call_command(
            'createsuperuser', interactive=False,
            username='boss', email='boss@example.com', stdout=StringIO(),
        )
        user = User.objects.get(username='boss')
        self.assertEqual(user.role, User.Role.OWNER)

    def test_superuser_role_can_still_be_chosen_explicitly(self):
        branch = Branch.objects.create(name='Head', code='HB', is_head=True)
        user = User.objects.create_superuser(
            'tech', 'tech@example.com', 'a-strong-pass-123',
            role=User.Role.MANAGER, branch=branch,
        )
        self.assertEqual(user.role, User.Role.MANAGER)


class BranchRequiredConstraintTests(TestCase):
    """The database itself rejects a non-owner without a branch."""

    def test_database_rejects_salesman_without_branch(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user('s', password='x', role=User.Role.SALESMAN)

    def test_database_rejects_removing_branch_from_manager(self):
        branch = Branch.objects.create(name='Head', code='HB', is_head=True)
        manager = User.objects.create_user('m', password='x', role=User.Role.MANAGER, branch=branch)
        manager.branch = None
        with self.assertRaises(IntegrityError), transaction.atomic():
            manager.save()

    def test_database_allows_owner_without_branch(self):
        owner = User.objects.create_user('o', password='x', role=User.Role.OWNER)
        self.assertIsNone(owner.branch)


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


class AdminExtraBranchesFormTests(TestCase):
    def setUp(self):
        self.hb = Branch.objects.create(name='Head', code='HB', is_head=True)
        self.sb1 = Branch.objects.create(name='Sub 1', code='SB1')

    def form_for(self, role):
        from .admin import AppUserChangeForm
        user = User.objects.create_user('u', password='x', role=role, branch=self.hb)
        data = {
            'username': 'u', 'role': role, 'branch': self.hb.pk,
            'extra_branches': [self.sb1.pk], 'date_joined': '2026-12-08 10:00:00',
            'is_active': True,
        }
        return AppUserChangeForm(data=data, instance=user)

    def test_admin_allows_extra_branches_for_manager(self):
        form = self.form_for(User.Role.MANAGER)
        self.assertTrue(form.is_valid(), form.errors)

    def test_admin_rejects_extra_branches_for_salesman(self):
        form = self.form_for(User.Role.SALESMAN)
        self.assertFalse(form.is_valid())
        self.assertIn('Only a Manager can have extra branches', str(form.errors))

