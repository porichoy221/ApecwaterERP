"""The business rules of inventory, tested through the service functions."""

import threading
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import TestCase, TransactionTestCase

from inventory import services
from inventory.models import Product, Stock, StockMovement
from .helpers import make_world


def quantity(branch, product):
    row = Stock.objects.filter(branch=branch, product=product).first()
    return row.quantity if row else 0


class ChangeStockTests(TestCase):
    def setUp(self):
        make_world(self)

    def test_adding_stock_creates_row_and_movement(self):
        m = services.change_stock(branch=self.hb, product=self.product, change=10,
                                  movement_type=StockMovement.Type.PURCHASE, user=self.owner)
        self.assertEqual(quantity(self.hb, self.product), 10)
        self.assertEqual(m.quantity_after, 10)
        self.assertEqual(m.created_by, self.owner)

    def test_removing_more_than_available_is_rejected_and_changes_nothing(self):
        services.change_stock(branch=self.hb, product=self.product, change=3,
                              movement_type=StockMovement.Type.PURCHASE, user=self.owner)
        with self.assertRaises(services.InsufficientStock):
            services.change_stock(branch=self.hb, product=self.product, change=-4,
                                  movement_type=StockMovement.Type.SALE, user=self.owner)
        self.assertEqual(quantity(self.hb, self.product), 3)
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_removing_exactly_all_stock_is_allowed(self):
        services.change_stock(branch=self.hb, product=self.product, change=3,
                              movement_type=StockMovement.Type.PURCHASE, user=self.owner)
        services.change_stock(branch=self.hb, product=self.product, change=-3,
                              movement_type=StockMovement.Type.SALE, user=self.owner)
        self.assertEqual(quantity(self.hb, self.product), 0)

    def test_removing_from_empty_branch_is_rejected(self):
        with self.assertRaises(services.InsufficientStock):
            services.change_stock(branch=self.hb, product=self.product, change=-1,
                                  movement_type=StockMovement.Type.SALE, user=self.owner)

    def test_stock_is_separate_per_branch(self):
        services.change_stock(branch=self.hb, product=self.product, change=5,
                              movement_type=StockMovement.Type.PURCHASE, user=self.owner)
        self.assertEqual(quantity(self.sb1, self.product), 0)
        with self.assertRaises(services.InsufficientStock):
            services.change_stock(branch=self.sb1, product=self.product, change=-1,
                                  movement_type=StockMovement.Type.SALE, user=self.owner)

    def test_pipe_can_change_by_part_metres(self):
        services.change_stock(branch=self.hb, product=self.pipe, change=Decimal('100'),
                              movement_type=StockMovement.Type.PURCHASE, user=self.owner)
        m = services.change_stock(branch=self.hb, product=self.pipe, change=Decimal('-12.75'),
                                  movement_type=StockMovement.Type.SALE, user=self.owner)
        self.assertEqual(m.quantity_after, Decimal('87.25'))

    def test_pieces_must_be_whole_numbers(self):
        with self.assertRaises(services.StockError):
            services.change_stock(branch=self.hb, product=self.product, change=Decimal('1.5'),
                                  movement_type=StockMovement.Type.PURCHASE, user=self.owner)
        self.assertFalse(StockMovement.objects.exists())

    def test_more_than_two_decimals_rejected(self):
        with self.assertRaises(services.StockError):
            services.change_stock(branch=self.hb, product=self.pipe, change=Decimal('1.005'),
                                  movement_type=StockMovement.Type.PURCHASE, user=self.owner)

    def test_float_quantity_rejected(self):
        with self.assertRaises(services.StockError):
            services.change_stock(branch=self.hb, product=self.pipe, change=1.5,
                                  movement_type=StockMovement.Type.PURCHASE, user=self.owner)

    def test_removing_part_metres_beyond_stock_rejected(self):
        services.change_stock(branch=self.hb, product=self.pipe, change=Decimal('3.00'),
                              movement_type=StockMovement.Type.PURCHASE, user=self.owner)
        with self.assertRaises(services.InsufficientStock):
            services.change_stock(branch=self.hb, product=self.pipe, change=Decimal('-3.01'),
                                  movement_type=StockMovement.Type.SALE, user=self.owner)

    def test_zero_change_is_rejected(self):
        with self.assertRaises(services.StockError):
            services.change_stock(branch=self.hb, product=self.product, change=0,
                                  movement_type=StockMovement.Type.ADJUSTMENT, user=self.owner,
                                  reason='x')

    def test_stock_always_equals_sum_of_movements(self):
        for change in (10, -3, 4, -11):
            services.change_stock(branch=self.hb, product=self.product, change=change,
                                  movement_type=StockMovement.Type.PURCHASE, user=self.owner)
        total = sum(StockMovement.objects.values_list('quantity_change', flat=True))
        self.assertEqual(total, 0)
        self.assertEqual(quantity(self.hb, self.product), total)


class OpeningStockTests(TestCase):
    def setUp(self):
        make_world(self)

    def test_owner_enters_opening_stock(self):
        m = services.enter_opening_stock(user=self.owner, branch=self.sb1, product=self.product, quantity=7)
        self.assertEqual(m.movement_type, StockMovement.Type.OPENING)
        self.assertEqual(quantity(self.sb1, self.product), 7)

    def test_opening_stock_only_once_per_branch_and_product(self):
        services.enter_opening_stock(user=self.owner, branch=self.hb, product=self.product, quantity=7)
        with self.assertRaises(services.StockError):
            services.enter_opening_stock(user=self.owner, branch=self.hb, product=self.product, quantity=2)
        self.assertEqual(quantity(self.hb, self.product), 7)

    def test_opening_quantity_must_be_positive(self):
        with self.assertRaises(services.StockError):
            services.enter_opening_stock(user=self.owner, branch=self.hb, product=self.product, quantity=0)

    def test_inactive_product_rejected(self):
        self.product.is_active = False
        self.product.save()
        with self.assertRaises(services.StockError):
            services.enter_opening_stock(user=self.owner, branch=self.hb, product=self.product, quantity=1)

    def test_manager_can_enter_at_own_branch_only(self):
        services.enter_opening_stock(user=self.mgr_hb, branch=self.hb, product=self.product, quantity=1)
        with self.assertRaises(PermissionDenied):
            services.enter_opening_stock(user=self.mgr_hb, branch=self.sb1, product=self.product, quantity=1)

    def test_manager_can_enter_at_extra_branch(self):
        self.mgr_hb.extra_branches.add(self.sb1)
        services.enter_opening_stock(user=self.mgr_hb, branch=self.sb1, product=self.product, quantity=1)
        self.assertEqual(quantity(self.sb1, self.product), 1)

    def test_salesman_and_accountant_cannot_enter_opening_stock(self):
        for user in (self.sales_hb, self.acc_hb):
            with self.assertRaises(PermissionDenied):
                services.enter_opening_stock(user=user, branch=self.hb, product=self.product, quantity=1)
        self.assertFalse(StockMovement.objects.exists())


class AdjustmentTests(TestCase):
    def setUp(self):
        make_world(self)
        services.enter_opening_stock(user=self.owner, branch=self.hb, product=self.product, quantity=5)

    def test_adjustment_needs_a_reason(self):
        for reason in ('', '   ', None):
            with self.assertRaises(services.StockError):
                services.adjust_stock(user=self.owner, branch=self.hb, product=self.product,
                                      change=-1, reason=reason)
        self.assertEqual(quantity(self.hb, self.product), 5)

    def test_adjustment_down_and_up(self):
        services.adjust_stock(user=self.mgr_hb, branch=self.hb, product=self.product,
                              change=-2, reason='Damaged in storage')
        services.adjust_stock(user=self.mgr_hb, branch=self.hb, product=self.product,
                              change=1, reason='Found one in the back room')
        self.assertEqual(quantity(self.hb, self.product), 4)
        last = StockMovement.objects.first()  # newest first
        self.assertEqual(last.reason, 'Found one in the back room')

    def test_adjustment_cannot_make_stock_negative(self):
        with self.assertRaises(services.InsufficientStock):
            services.adjust_stock(user=self.owner, branch=self.hb, product=self.product,
                                  change=-6, reason='Lost')
        self.assertEqual(quantity(self.hb, self.product), 5)

    def test_salesman_cannot_adjust(self):
        with self.assertRaises(PermissionDenied):
            services.adjust_stock(user=self.sales_hb, branch=self.hb, product=self.product,
                                  change=-1, reason='x')

    def test_inactive_product_can_still_be_written_off(self):
        Product.objects.filter(pk=self.product.pk).update(is_active=False)
        self.product.refresh_from_db()
        services.adjust_stock(user=self.owner, branch=self.hb, product=self.product,
                              change=-5, reason='Discontinued, written off')
        self.assertEqual(quantity(self.hb, self.product), 0)


class ConcurrentStockTests(TransactionTestCase):
    """Two people take the last unit at the same moment: exactly one wins.

    TransactionTestCase is needed because each thread uses its own database
    connection and real transactions (the row lock only matters then).
    """

    def setUp(self):
        make_world(self)
        services.enter_opening_stock(user=self.owner, branch=self.hb, product=self.product, quantity=1)

    def test_only_one_of_two_simultaneous_removals_succeeds(self):
        start = threading.Barrier(2)
        results = []

        def take_last_unit():
            try:
                start.wait()
                services.adjust_stock(user=self.owner, branch=self.hb, product=self.product,
                                      change=-1, reason='concurrency test')
                results.append('ok')
            except services.InsufficientStock:
                results.append('refused')
            finally:
                connection.close()

        threads = [threading.Thread(target=take_last_unit) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(sorted(results), ['ok', 'refused'])
        self.assertEqual(quantity(self.hb, self.product), 0)
        self.assertEqual(StockMovement.objects.filter(quantity_change=-1).count(), 1)
