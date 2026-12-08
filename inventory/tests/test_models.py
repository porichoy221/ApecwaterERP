"""Rules the DATABASE enforces, even if some future code forgets the service."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from inventory.models import Product, Stock, StockMovement
from .helpers import make_world


class StockConstraintTests(TestCase):
    def setUp(self):
        make_world(self)

    def test_database_rejects_negative_stock(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Stock.objects.create(branch=self.hb, product=self.product, quantity=-1)

    def test_database_allows_one_stock_row_per_branch_and_product(self):
        Stock.objects.create(branch=self.hb, product=self.product, quantity=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Stock.objects.create(branch=self.hb, product=self.product, quantity=2)

    def test_database_rejects_negative_price(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Product.objects.create(code='X', name='X', category=self.category,
                                   selling_price=Decimal('-1.00'), min_price=Decimal('-2.00'))

    def test_database_rejects_min_price_above_selling_price(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Product.objects.create(code='X', name='X', category=self.category,
                                   selling_price=Decimal('100.00'), min_price=Decimal('100.01'))

    def test_product_code_is_unique(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Product.objects.create(code='F-01', name='Copy', category=self.category,
                                   selling_price=Decimal('1.00'), min_price=Decimal('1.00'))

    def test_category_with_products_cannot_be_deleted(self):
        with self.assertRaises(ProtectedError):
            self.category.delete()


class MovementConstraintTests(TestCase):
    def setUp(self):
        make_world(self)

    def movement(self, **kwargs):
        data = dict(branch=self.hb, product=self.product, movement_type=StockMovement.Type.OPENING,
                    quantity_change=5, quantity_after=5, created_by=self.owner)
        data.update(kwargs)
        return StockMovement.objects.create(**data)

    def test_second_opening_for_same_branch_and_product_rejected(self):
        self.movement()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.movement()

    def test_opening_allowed_at_another_branch(self):
        self.movement()
        self.movement(branch=self.sb1)  # should not raise

    def test_adjustment_without_reason_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.movement(movement_type=StockMovement.Type.ADJUSTMENT, reason='')

    def test_zero_change_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.movement(quantity_change=0)

    def test_movement_cannot_be_edited(self):
        m = self.movement()
        m.quantity_change = 50
        with self.assertRaises(ValidationError):
            m.save()

    def test_movement_cannot_be_deleted(self):
        m = self.movement()
        with self.assertRaises(ValidationError):
            m.delete()
        with self.assertRaises(ValidationError):
            StockMovement.objects.all().delete()
        with self.assertRaises(ValidationError):
            StockMovement.objects.update(quantity_change=1)
        self.assertEqual(StockMovement.objects.count(), 1)


class SeedDemoInventorySafetyTests(TestCase):
    def test_refuses_to_run_in_production(self):
        from io import StringIO
        from django.core.management import CommandError, call_command
        from django.test import override_settings
        with override_settings(DEBUG=False), self.assertRaises(CommandError):
            call_command('seed_demo_inventory', stdout=StringIO())
        self.assertFalse(Product.objects.exists())
