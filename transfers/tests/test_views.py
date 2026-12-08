from decimal import Decimal as D

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from inventory import services as inventory_services
from inventory.models import Stock
from inventory.tests.helpers import make_world
from transfers import services
from transfers.models import StockTransfer


class TransferPageTests(TestCase):
    def setUp(self):
        make_world(self)
        self.mgr_sb1 = User.objects.create_user('mgr1', password='x', role=User.Role.MANAGER, branch=self.sb1)
        inventory_services.enter_opening_stock(user=self.owner, branch=self.hb, product=self.product, quantity=10)
        self.t = services.send_transfer(user=self.owner, from_branch=self.hb, to_branch=self.sb1,
                                        items=[(self.product, 3)])

    def get(self, user, name, *args):
        self.client.force_login(user)
        return self.client.get(reverse(name, args=args))

    def test_everyone_can_view_transfers_of_their_branches(self):
        for user in (self.owner, self.mgr_hb, self.acc_hb, self.sales_hb, self.sales_sb1):
            self.assertEqual(self.get(user, 'transfers_list').status_code, 200)
            self.assertEqual(self.get(user, 'transfers_detail', self.t.pk).status_code, 200)

    def test_other_branch_cannot_see_transfer(self):
        sb2 = self.hb.__class__.objects.create(name='Sub 2', code='SB2')
        s2 = User.objects.create_user('s2', password='x', role=User.Role.SALESMAN, branch=sb2)
        self.assertEqual(self.get(s2, 'transfers_detail', self.t.pk).status_code, 404)
        self.assertEqual(list(self.get(s2, 'transfers_list').context['transfers']), [])

    def test_accountant_cannot_open_action_pages(self):
        self.assertEqual(self.get(self.acc_hb, 'transfers_create').status_code, 403)
        self.assertEqual(self.get(self.acc_hb, 'transfers_cancel', self.t.pk).status_code, 403)

    def test_salesman_can_open_action_pages(self):
        self.assertEqual(self.get(self.sales_hb, 'transfers_create').status_code, 200)
        self.assertEqual(self.get(self.sales_hb, 'transfers_cancel', self.t.pk).status_code, 200)
        self.assertEqual(self.get(self.sales_sb1, 'transfers_receive', self.t.pk).status_code, 200)

    def test_detail_shows_receive_only_to_receiving_side(self):
        self.assertContains(self.get(self.mgr_sb1, 'transfers_detail', self.t.pk), reverse('transfers_receive', args=[self.t.pk]))
        self.assertNotContains(self.get(self.mgr_hb, 'transfers_detail', self.t.pk), reverse('transfers_receive', args=[self.t.pk]))

    def test_receive_page_posts(self):
        self.client.force_login(self.mgr_sb1)
        r = self.client.post(reverse('transfers_receive', args=[self.t.pk]))
        self.assertRedirects(r, reverse('transfers_detail', args=[self.t.pk]))
        self.assertEqual(Stock.objects.get(branch=self.sb1, product=self.product).quantity, 3)

    def test_sender_posting_receive_is_refused(self):
        self.client.force_login(self.mgr_hb)
        r = self.client.post(reverse('transfers_receive', args=[self.t.pk]))
        self.assertEqual(r.status_code, 403)
        self.t.refresh_from_db()
        self.assertEqual(self.t.status, 'pending')

    def test_create_form(self):
        self.client.force_login(self.mgr_hb)
        r = self.client.post(reverse('transfers_create'), {
            'from_branch': self.hb.pk, 'to_branch': self.sb1.pk, 'note': '',
            'items-TOTAL_FORMS': '2', 'items-INITIAL_FORMS': '0',
            'items-0-product': self.product.pk, 'items-0-quantity': '2'})
        new = StockTransfer.objects.latest('pk')
        self.assertRedirects(r, reverse('transfers_detail', args=[new.pk]))
        self.assertEqual(Stock.objects.get(branch=self.hb, product=self.product).quantity, D('5'))

    def test_create_form_shows_stock_error(self):
        self.client.force_login(self.mgr_hb)
        r = self.client.post(reverse('transfers_create'), {
            'from_branch': self.hb.pk, 'to_branch': self.sb1.pk, 'note': '',
            'items-TOTAL_FORMS': '1', 'items-INITIAL_FORMS': '0',
            'items-0-product': self.product.pk, 'items-0-quantity': '99'})
        self.assertContains(r, 'Not enough stock')

    def test_reject_page(self):
        self.client.force_login(self.mgr_sb1)
        r = self.client.post(reverse('transfers_reject', args=[self.t.pk]), {'reason': 'Damaged'})
        self.assertRedirects(r, reverse('transfers_detail', args=[self.t.pk]))
        self.assertEqual(Stock.objects.get(branch=self.hb, product=self.product).quantity, 10)
