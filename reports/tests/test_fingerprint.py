"""The data fingerprint used by the restore drill (deploy/restore_drill.sh)."""
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from sales.tests.helpers import make_shop


def fingerprint():
    out = StringIO()
    call_command('data_fingerprint', stdout=out)
    return out.getvalue()


class FingerprintTests(TestCase):
    def setUp(self):
        make_shop(self)

    def test_lists_tables_with_counts_and_totals(self):
        text = fingerprint()
        self.assertIn('inventory.StockMovement: max_id=', text)
        self.assertIn('sum_quantity_change=', text)
        self.assertIn('accounts.User:', text)
        self.assertNotIn('sessions.', text)   # changes on every login, so skipped

    def test_changes_when_data_changes(self):
        before = fingerprint()
        self.assertEqual(before, fingerprint())   # same data, same text
        from branches.models import Branch
        Branch.objects.create(name='New branch', code='NB')
        self.assertNotEqual(before, fingerprint())
