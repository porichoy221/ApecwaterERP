"""Changing a transfer's status later (owner request 2026-12-08, D-33)."""

from decimal import Decimal as D

from django.core.exceptions import PermissionDenied
from django.urls import reverse

from audit.models import AuditLog
from inventory.models import StockMovement
from transfers import services
from transfers.models import StockTransfer, TransferStatusChange
from .test_services import TransferTestCase, stock

Status = StockTransfer.Status


class StatusChangeTests(TransferTestCase):
    def setUp(self):
        super().setUp()
        self.t = self.send(items=[(self.product, 4)])          # HB 10 -> 6, in transit 4

    def change(self, status, user=None, reason='Wrong entry'):
        self.t = services.change_transfer_status(user=user or self.owner, transfer=self.t, status=status,
                                                 reason=reason)
        return self.t

    def history(self):
        return [(h.from_status, h.to_status) for h in TransferStatusChange.objects.filter(transfer=self.t)]

    def test_received_by_mistake_then_rejected(self):
        self.change(Status.RECEIVED, user=self.mgr_sb1)
        self.assertEqual((stock(self.hb, self.product), stock(self.sb1, self.product)), (6, 4))
        t = self.change(Status.REJECTED, user=self.mgr_sb1)     # undo receipt, then reject
        self.assertEqual(t.status, Status.REJECTED)
        self.assertEqual((stock(self.hb, self.product), stock(self.sb1, self.product)), (10, 0))
        self.assertEqual(self.history(), [('', 'pending'), ('pending', 'received'), ('received', 'pending'),
                                          ('pending', 'rejected')])
        self.assertTrue(AuditLog.objects.filter(action='transfer.reopened', reason='Wrong entry').exists())
        # Stock = sum of movements, still.
        moves = StockMovement.objects.filter(branch=self.sb1, product=self.product)
        self.assertEqual(sum(m.quantity_change for m in moves), D('0'))

    def test_cancelled_put_back_in_transit_then_received(self):
        self.change(Status.CANCELLED, user=self.mgr_hb)
        self.assertEqual(stock(self.hb, self.product), 10)
        self.change(Status.PENDING, user=self.mgr_hb)
        self.t.refresh_from_db()
        self.assertEqual((self.t.status, self.t.decided_by, self.t.decision_reason), ('pending', None, ''))
        self.assertEqual(stock(self.hb, self.product), 6)
        self.change(Status.RECEIVED, user=self.mgr_sb1)
        self.assertEqual(stock(self.sb1, self.product), 4)

    def test_cannot_undo_when_goods_are_gone(self):
        self.change(Status.RECEIVED, user=self.mgr_sb1)
        from inventory import services as inventory_services
        inventory_services.change_stock(branch=self.sb1, product=self.product, change=-3,
                                        movement_type=StockMovement.Type.ADJUSTMENT, user=self.owner, reason='sold')
        with self.assertRaises(inventory_services.StockError):
            self.change(Status.REJECTED, user=self.mgr_sb1)
        self.t.refresh_from_db()
        self.assertEqual(self.t.status, Status.RECEIVED)          # nothing changed
        self.assertEqual(stock(self.sb1, self.product), 1)

    def test_who_may_change_what(self):
        # In transit: receiver receives/rejects, sender cancels; salesmen of those branches too.
        self.assertEqual(services.allowed_statuses(self.mgr_sb1, self.t), [Status.RECEIVED, Status.REJECTED])
        self.assertEqual(services.allowed_statuses(self.mgr_hb, self.t), [Status.CANCELLED])
        self.assertEqual(services.allowed_statuses(self.acc_hb, self.t), [])
        self.change(Status.RECEIVED, user=self.mgr_sb1)
        self.t.refresh_from_db()
        # Decided: only Owner/Manager of the branch holding the goods (the receiver).
        self.assertEqual(services.allowed_statuses(self.sales_sb1, self.t), [])
        self.assertEqual(services.allowed_statuses(self.mgr_hb, self.t), [])
        self.assertEqual(services.allowed_statuses(self.mgr_sb1, self.t), [Status.PENDING, Status.REJECTED])
        with self.assertRaises(PermissionDenied):
            self.change(Status.PENDING, user=self.mgr_hb)

    def test_reason_required_for_corrections(self):
        self.change(Status.RECEIVED, user=self.mgr_sb1, reason='')
        with self.assertRaises(services.TransferError):
            self.change(Status.PENDING, user=self.owner, reason='  ')

    def test_history_is_never_edited(self):
        row = TransferStatusChange.objects.first()
        with self.assertRaises(ValueError):
            row.save()
        with self.assertRaises(ValueError):
            row.delete()


class StatusPageTests(TransferTestCase):
    def setUp(self):
        super().setUp()
        self.t = self.send(items=[(self.product, 4)])

    def test_page_changes_status_and_shows_history(self):
        self.client.force_login(self.mgr_sb1)
        url = reverse('transfers_status', args=[self.t.pk])
        self.assertContains(self.client.get(url), 'Received')
        r = self.client.post(url, {'status': 'received', 'reason': ''})
        self.assertRedirects(r, reverse('transfers_detail', args=[self.t.pk]))
        r = self.client.post(url, {'status': 'pending', 'reason': ''})
        self.assertContains(r, 'Say why')
        self.client.post(url, {'status': 'pending', 'reason': 'Counted wrong'})
        self.t.refresh_from_db()
        self.assertEqual(self.t.status, 'pending')
        page = self.client.get(reverse('transfers_detail', args=[self.t.pk]))
        self.assertContains(page, 'Counted wrong')
        self.assertContains(page, 'Change status')

    def test_page_refuses_users_without_choices(self):
        self.client.force_login(self.acc_hb)
        r = self.client.get(reverse('transfers_status', args=[self.t.pk]))
        self.assertEqual(r.status_code, 403)                  # accountants never handle transfers
        self.client.force_login(self.sales_hb)               # sender salesman: may cancel
        self.assertEqual(self.client.get(reverse('transfers_status', args=[self.t.pk])).status_code, 200)
