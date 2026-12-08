from io import StringIO

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase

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
