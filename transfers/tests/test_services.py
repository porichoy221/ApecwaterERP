"""Transfer rules: pending / received / rejected / cancelled paths."""

import threading
from decimal import Decimal as D

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase

from inventory import services as inventory_services
from inventory.models import Stock, StockMovement
from inventory.tests.helpers import make_world
from transfers import services
from transfers.models import StockTransfer


def stock(branch, product):
    row = Stock.objects.filter(branch=branch, product=product).first()
    return row.quantity if row else D('0')


class TransferTestCase(TestCase):
    def setUp(self):
        make_world(self)
        self.mgr_sb1 = type(self.mgr_hb).objects.create_user(
            'mgr1', password='x', role='manager', branch=self.sb1)
        inventory_services.enter_opening_stock(user=self.owner, branch=self.hb, product=self.product, quantity=10)
        inventory_services.enter_opening_stock(user=self.owner, branch=self.hb, product=self.pipe, quantity=100)

    def send(self, user=None, items=None, **kwargs):
        return services.send_transfer(
            user=user or self.mgr_hb, from_branch=kwargs.pop('from_branch', self.hb),
            to_branch=kwargs.pop('to_branch', self.sb1),
            items=[(self.product, 4), (self.pipe, D('12.5'))] if items is None else items, **kwargs)


class SendTests(TransferTestCase):
    def test_send_takes_stock_out_and_receiver_gets_nothing_yet(self):
        t = self.send()
        self.assertEqual(t.status, 'pending')
        self.assertEqual(stock(self.hb, self.product), 6)
        self.assertEqual(stock(self.hb, self.pipe), D('87.5'))
        self.assertEqual(stock(self.sb1, self.product), 0)  # in transit, not available
        self.assertEqual(StockMovement.objects.filter(movement_type='transfer_out').count(), 2)

    def test_not_enough_stock_saves_nothing(self):
        with self.assertRaises(inventory_services.InsufficientStock):
            self.send(items=[(self.pipe, 5), (self.product, 11)])
        self.assertFalse(StockTransfer.objects.exists())
        self.assertEqual(stock(self.hb, self.pipe), 100)

    def test_same_branch_rejected(self):
        with self.assertRaises(services.TransferError):
            self.send(to_branch=self.hb)

    def test_empty_and_duplicate_lines_rejected(self):
        with self.assertRaises(services.TransferError):
            self.send(items=[])
        with self.assertRaises(services.TransferError):
            self.send(items=[(self.product, 1), (self.product, 1)])

    def test_half_a_piece_rejected(self):
        with self.assertRaises(inventory_services.StockError):
            self.send(items=[(self.product, D('0.5'))])

    def test_who_can_send(self):
        self.send(user=self.owner)
        self.send(user=self.sales_hb)  # salesman at the sending branch may send
        for user in (self.mgr_sb1, self.sales_sb1, self.acc_hb):  # other branch, or accountant
            with self.assertRaises(PermissionDenied):
                self.send(user=user)

    def test_database_rejects_transfer_to_same_branch(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            StockTransfer.objects.create(from_branch=self.hb, to_branch=self.hb, created_by=self.owner)


class DecisionTests(TransferTestCase):
    def test_receive_makes_stock_available_at_receiver(self):
        t = services.receive_transfer(user=self.mgr_sb1, transfer=self.send())
        self.assertEqual(t.status, 'received')
        self.assertEqual(t.decided_by, self.mgr_sb1)
        self.assertEqual(stock(self.sb1, self.product), 4)
        self.assertEqual(stock(self.sb1, self.pipe), D('12.5'))
        self.assertEqual(stock(self.hb, self.product), 6)

    def test_reject_returns_goods_to_sender(self):
        t = services.reject_transfer(user=self.mgr_sb1, transfer=self.send(), reason='Wrong model sent')
        self.assertEqual(t.status, 'rejected')
        self.assertEqual(stock(self.hb, self.product), 10)
        self.assertEqual(stock(self.hb, self.pipe), 100)
        self.assertEqual(stock(self.sb1, self.product), 0)
        self.assertEqual(StockMovement.objects.filter(movement_type='transfer_return').count(), 2)

    def test_cancel_returns_goods_to_sender(self):
        t = services.cancel_transfer(user=self.mgr_hb, transfer=self.send(), reason='Sent by mistake')
        self.assertEqual(t.status, 'cancelled')
        self.assertEqual(stock(self.hb, self.product), 10)

    def test_reject_and_cancel_need_a_reason(self):
        t = self.send()
        with self.assertRaises(services.TransferError):
            services.reject_transfer(user=self.mgr_sb1, transfer=t, reason=' ')
        with self.assertRaises(services.TransferError):
            services.cancel_transfer(user=self.mgr_hb, transfer=t, reason='')

    def test_decided_transfer_cannot_be_decided_again(self):
        t = self.send()
        services.receive_transfer(user=self.mgr_sb1, transfer=t)
        with self.assertRaises(services.TransferError):
            services.receive_transfer(user=self.owner, transfer=t)
        with self.assertRaises(services.TransferError):
            services.cancel_transfer(user=self.owner, transfer=t, reason='too late')
        self.assertEqual(stock(self.sb1, self.product), 4)

    def test_only_receiving_side_can_receive_or_reject(self):
        t = self.send()
        for user in (self.mgr_hb, self.sales_hb, self.acc_hb):  # sending side, or accountant
            with self.assertRaises(PermissionDenied):
                services.receive_transfer(user=user, transfer=t)
            with self.assertRaises(PermissionDenied):
                services.reject_transfer(user=user, transfer=t, reason='x')
        services.receive_transfer(user=self.owner, transfer=t)  # Owner may

    def test_only_sending_side_can_cancel(self):
        t = self.send()
        for user in (self.mgr_sb1, self.sales_sb1, self.acc_hb):
            with self.assertRaises(PermissionDenied):
                services.cancel_transfer(user=user, transfer=t, reason='x')
        services.cancel_transfer(user=self.sales_hb, transfer=t, reason='Sent by mistake')

    def test_salesman_of_receiving_branch_can_receive_and_reject(self):
        services.receive_transfer(user=self.sales_sb1, transfer=self.send())
        services.reject_transfer(user=self.sales_sb1, transfer=self.send(), reason='Wrong item')
        self.assertEqual(stock(self.sb1, self.product), 4)

    def test_manager_with_extra_branch_can_receive_there(self):
        self.mgr_hb.extra_branches.add(self.sb1)
        t = self.send(user=self.owner)
        services.receive_transfer(user=self.mgr_hb, transfer=t)
        self.assertEqual(stock(self.sb1, self.product), 4)

    def test_total_stock_is_unchanged_by_a_full_round_trip(self):
        services.receive_transfer(user=self.mgr_sb1, transfer=self.send())
        back = services.send_transfer(user=self.mgr_sb1, from_branch=self.sb1, to_branch=self.hb,
                                      items=[(self.product, 4)])
        services.receive_transfer(user=self.mgr_hb, transfer=back)
        self.assertEqual(stock(self.hb, self.product) + stock(self.sb1, self.product), 10)

    def test_visible_to(self):
        t = self.send()
        sb2 = type(self.hb).objects.create(name='Sub 2', code='SB2')
        sales_sb2 = type(self.mgr_hb).objects.create_user('s2', password='x', role='salesman', branch=sb2)
        self.assertIn(t, StockTransfer.objects.visible_to(self.sales_sb1))  # receiving side
        self.assertIn(t, StockTransfer.objects.visible_to(self.sales_hb))   # sending side
        self.assertNotIn(t, StockTransfer.objects.visible_to(sales_sb2))


class ConcurrentDecisionTests(TransactionTestCase):
    """Receive and cancel at the same moment: exactly one wins, and the goods
    are never counted twice."""

    def setUp(self):
        make_world(self)
        self.mgr_sb1 = type(self.mgr_hb).objects.create_user('mgr1', password='x', role='manager', branch=self.sb1)
        inventory_services.enter_opening_stock(user=self.owner, branch=self.hb, product=self.product, quantity=5)
        self.transfer = services.send_transfer(user=self.owner, from_branch=self.hb, to_branch=self.sb1,
                                               items=[(self.product, 5)])

    def test_receive_and_cancel_at_once(self):
        start = threading.Barrier(2)
        results = []

        def run(action):
            try:
                start.wait()
                action()
                results.append('ok')
            except services.TransferError:
                results.append('refused')
            finally:
                connection.close()

        threads = [
            threading.Thread(target=run, args=(lambda: services.receive_transfer(
                user=self.mgr_sb1, transfer=self.transfer),)),
            threading.Thread(target=run, args=(lambda: services.cancel_transfer(
                user=self.owner, transfer=self.transfer, reason='race'),)),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), ['ok', 'refused'])
        self.assertEqual(stock(self.hb, self.product) + stock(self.sb1, self.product), 5)
