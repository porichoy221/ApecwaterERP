"""Purchasing pages: who may open them, and the purchase form end to end."""

from decimal import Decimal as D

from django.test import TestCase
from django.urls import reverse

from inventory.models import Stock
from inventory.tests.helpers import make_world
from purchasing import services
from purchasing.models import Purchase, Supplier
from .test_services import TODAY


class PurchasingPageTests(TestCase):
    def setUp(self):
        make_world(self)
        self.supplier = Supplier.objects.create(name='Aqua Parts Ltd')
        self.purchase = services.create_purchase(
            user=self.owner, branch=self.hb, supplier=self.supplier,
            items=[(self.product, 2, D('100'))], purchase_date=TODAY)

    def status(self, user, name, *args):
        self.client.force_login(user)
        return self.client.get(reverse(name, args=args)).status_code

    def test_purchasing_roles_can_open_pages_salesman_cannot(self):
        pages = [('purchasing_suppliers',), ('purchasing_supplier_create',),
                 ('purchasing_supplier', self.supplier.pk), ('purchasing_pay', self.supplier.pk),
                 ('purchasing_purchases',), ('purchasing_purchase_create',),
                 ('purchasing_purchase', self.purchase.pk)]
        for name, *args in pages:
            for user in (self.owner, self.mgr_hb, self.acc_hb):
                self.assertEqual(self.status(user, name, *args), 200, (user.role, name))
            self.assertEqual(self.status(self.sales_hb, name, *args), 403, name)

    def test_only_owner_and_manager_open_reversal_page(self):
        for user in (self.owner, self.mgr_hb):
            self.assertEqual(self.status(user, 'purchasing_purchase_reverse', self.purchase.pk), 200)
        for user in (self.acc_hb, self.sales_hb):
            self.assertEqual(self.status(user, 'purchasing_purchase_reverse', self.purchase.pk), 403)

    def test_menu_shows_purchases_only_to_purchasing_roles(self):
        self.client.force_login(self.acc_hb)
        self.assertContains(self.client.get(reverse('dashboard')), reverse('purchasing_purchases'))
        self.client.force_login(self.sales_hb)
        self.assertNotContains(self.client.get(reverse('dashboard')), reverse('purchasing_purchases'))

    def test_supplier_list_shows_company_wide_balance(self):
        services.create_purchase(user=self.owner, branch=self.sb1, supplier=self.supplier,
                                 items=[(self.product, 1, D('50'))], purchase_date=TODAY)
        self.client.force_login(self.mgr_hb)
        r = self.client.get(reverse('purchasing_suppliers'))
        self.assertEqual(r.context['suppliers'][0].balance, D('250.00'))

    def form_data(self, **overrides):
        data = {'branch': self.hb.pk, 'supplier': self.supplier.pk, 'bill_no': 'B-77',
                'purchase_date': '2026-12-08', 'paid_amount': '', 'payment_method': '', 'note': '',
                'items-TOTAL_FORMS': '3', 'items-INITIAL_FORMS': '0',
                'items-0-product': self.pipe.pk, 'items-0-quantity': '30.5', 'items-0-unit_cost': '12.00'}
        data.update(overrides)
        return data

    def test_purchase_form_saves_and_raises_stock(self):
        self.client.force_login(self.acc_hb)
        r = self.client.post(reverse('purchasing_purchase_create'),
                             self.form_data(paid_amount='100', payment_method='cash'))
        new = Purchase.objects.latest('pk')
        self.assertRedirects(r, reverse('purchasing_purchase', args=[new.pk]))
        self.assertEqual(new.total, D('366.00'))
        self.assertEqual(Stock.objects.get(branch=self.hb, product=self.pipe).quantity, D('30.5'))
        self.assertEqual(services.supplier_balance(self.supplier), D('466.00'))

    def test_new_supplier_added_with_the_purchase(self):
        self.client.force_login(self.acc_hb)
        r = self.client.post(reverse('purchasing_purchase_create'), self.form_data(
            supplier='', new_supplier_name='  Pure  Water Ltd ', new_supplier_phone='01700', new_supplier_email='a@b.com'))
        new = Purchase.objects.latest('pk')
        self.assertRedirects(r, reverse('purchasing_purchase', args=[new.pk]))
        self.assertEqual((new.supplier.name, new.supplier.email), ('Pure Water Ltd', 'a@b.com'))
        self.assertEqual(services.supplier_balance(new.supplier), D('366.00'))

    def test_typed_name_of_existing_supplier_reuses_it(self):
        self.client.force_login(self.acc_hb)
        self.client.post(reverse('purchasing_purchase_create'), self.form_data(
            supplier='', new_supplier_name=self.supplier.name.upper()))
        self.assertEqual(Purchase.objects.latest('pk').supplier, self.supplier)
        self.assertEqual(Supplier.objects.count(), 1)

    def test_supplier_needed_and_not_both(self):
        self.client.force_login(self.acc_hb)
        r = self.client.post(reverse('purchasing_purchase_create'), self.form_data(supplier=''))
        self.assertContains(r, 'Choose a supplier, or type the name of a new one')
        r = self.client.post(reverse('purchasing_purchase_create'), self.form_data(new_supplier_name='X'))
        self.assertContains(r, 'not both')

    def test_failed_purchase_adds_no_supplier(self):
        self.client.force_login(self.acc_hb)
        self.client.post(reverse('purchasing_purchase_create'), self.form_data(
            supplier='', new_supplier_name='Ghost Ltd', paid_amount='99999', payment_method='cash'))
        self.assertFalse(Supplier.objects.filter(name='Ghost Ltd').exists())

    def test_half_filled_line_shows_error(self):
        self.client.force_login(self.owner)
        r = self.client.post(reverse('purchasing_purchase_create'),
                             self.form_data(**{'items-1-product': self.product.pk}))
        self.assertContains(r, 'or leave the whole line empty')
        self.assertEqual(Purchase.objects.count(), 1)

    def test_service_error_shown_on_form(self):
        self.client.force_login(self.owner)
        r = self.client.post(reverse('purchasing_purchase_create'), self.form_data(
            **{'items-0-product': self.product.pk, 'items-0-quantity': '1.5'}))
        self.assertContains(r, 'not a whole number')
        self.assertEqual(Purchase.objects.count(), 1)

    def test_manager_cannot_enter_purchase_for_other_branch(self):
        self.client.force_login(self.mgr_hb)
        r = self.client.post(reverse('purchasing_purchase_create'), self.form_data(branch=self.sb1.pk))
        self.assertEqual(r.status_code, 200)  # SB1 is not a valid choice for this manager
        self.assertEqual(Purchase.objects.count(), 1)

    def test_payment_and_reversal_pages(self):
        self.client.force_login(self.mgr_hb)
        r = self.client.post(reverse('purchasing_pay', args=[self.supplier.pk]), {
            'branch': self.hb.pk, 'amount': '50.00', 'method': 'bkash', 'paid_on': '2026-12-08'})
        self.assertRedirects(r, reverse('purchasing_supplier', args=[self.supplier.pk]))
        self.assertEqual(services.supplier_balance(self.supplier), D('150.00'))
        r = self.client.post(reverse('purchasing_purchase_reverse', args=[self.purchase.pk]), {'reason': 'Wrong bill'})
        self.assertRedirects(r, reverse('purchasing_purchase', args=[self.purchase.pk]))
        self.assertEqual(services.supplier_balance(self.supplier), D('-50.00'))
