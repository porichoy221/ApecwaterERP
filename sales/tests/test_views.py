"""Sales, customer and payment pages."""

from decimal import Decimal as D

from django.test import TestCase
from django.urls import reverse

from customers.models import Customer
from inventory.models import Stock
from sales import services
from sales.models import Sale
from sales.services import Line
from .helpers import make_shop


class PageTests(TestCase):
    def setUp(self):
        make_shop(self)
        self.sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                         lines=[Line(self.product, 2)], payments=[('cash', D('100'))])

    def get(self, user, name, *args):
        self.client.force_login(user)
        return self.client.get(reverse(name, args=args))

    def test_everyone_can_view_sales_customers_and_accounts(self):
        for user in (self.owner, self.mgr_hb, self.acc_hb, self.sales_hb):
            for name, args in (('sales_list', ()), ('sales_detail', (self.sale.pk,)), ('customers_list', ()),
                               ('sales_customer_account', (self.customer.pk,))):
                self.assertEqual(self.get(user, name, *args).status_code, 200, (user.role, name))

    def test_accountant_cannot_open_new_sale(self):
        self.assertEqual(self.get(self.acc_hb, 'sales_create').status_code, 403)
        self.assertEqual(self.get(self.sales_hb, 'sales_create').status_code, 200)

    def test_other_branch_cannot_see_invoice(self):
        self.assertEqual(self.get(self.sales_sb1, 'sales_detail', self.sale.pk).status_code, 404)
        self.assertEqual(list(self.get(self.sales_sb1, 'sales_list').context['sales']), [])

    def test_customer_account_shows_only_visible_branch_balances(self):
        r = self.get(self.sales_sb1, 'sales_customer_account', self.customer.pk)
        self.assertEqual([(b.code, bal) for b, bal in r.context['balances']], [('SB1', D('0.00'))])
        r = self.get(self.owner, 'sales_customer_account', self.customer.pk)
        self.assertIn(('HB', D('400.00')), [(b.code, bal) for b, bal in r.context['balances']])

    def test_sale_list_shows_due(self):
        r = self.get(self.owner, 'sales_list')
        self.assertEqual(r.context['sales'][0].due, D('400.00'))

    def sale_data(self, **overrides):
        data = {'branch': self.hb.pk, 'customer_phone': '01711-000000', 'note': '',
                'invoice_discount_kind': 'percent', 'invoice_discount_value': '',
                'lines-TOTAL_FORMS': '3', 'lines-INITIAL_FORMS': '0',
                'lines-0-product': self.product.pk, 'lines-0-quantity': '2',
                'lines-0-discount_kind': 'amount', 'lines-0-discount_value': '50',
                'lines-1-product': self.pipe.pk, 'lines-1-quantity': '1.5', 'lines-1-is_free': 'on',
                'pays-TOTAL_FORMS': '3', 'pays-INITIAL_FORMS': '0',
                'pays-0-method': 'cash', 'pays-0-amount': '200', 'pays-1-method': 'bkash', 'pays-1-amount': '100'}
        data.update(overrides)
        return data

    def test_new_sale_form_end_to_end(self):
        self.client.force_login(self.sales_hb)
        r = self.client.post(reverse('sales_create'), self.sale_data())
        sale = Sale.objects.latest('pk')
        self.assertRedirects(r, reverse('sales_detail', args=[sale.pk]))
        self.assertEqual(sale.invoice_no, 'HB-000002')
        self.assertEqual(sale.total, D('450.00'))                  # 500 - 50; pipe free
        self.assertEqual(services.amount_due(sale), D('150.00'))
        self.assertEqual(Stock.objects.get(branch=self.hb, product=self.pipe).quantity, D('498.5'))
        self.assertContains(self.client.get(r['Location']), 'Free')

    def test_unknown_phone_shows_error(self):
        self.client.force_login(self.sales_hb)
        r = self.client.post(reverse('sales_create'), self.sale_data(customer_phone='01999999999'))
        self.assertContains(r, 'Add the customer first')

    def test_below_minimum_price_shows_error(self):
        self.client.force_login(self.sales_hb)
        r = self.client.post(reverse('sales_create'), self.sale_data(**{'lines-0-unit_price': '150'}))
        self.assertContains(r, 'below the minimum price')
        self.assertEqual(Sale.objects.count(), 1)

    def test_walk_in_sale(self):
        self.client.force_login(self.sales_hb)
        r = self.client.post(reverse('sales_create'), self.sale_data(
            customer_phone='', **{'pays-0-amount': '350'}))
        self.assertEqual(r.status_code, 302)
        self.assertIsNone(Sale.objects.latest('pk').customer)

    def test_receive_payment_page(self):
        self.client.force_login(self.acc_hb)
        r = self.client.post(reverse('sales_receive_payment', args=[self.customer.pk]), {
            'branch': self.hb.pk, 'amount': '1000', 'method': 'nagad', 'note': ''})
        self.assertRedirects(r, reverse('sales_customer_account', args=[self.customer.pk]))
        self.assertEqual(services.customer_balance(self.customer, self.hb), D('-600.00'))

    def test_new_customer_form_normalises_phone(self):
        self.client.force_login(self.sales_hb)
        r = self.client.post(reverse('customers_create'), {'name': 'Karim', 'phone': '01811 22 33 44',
                                                            'address': '', 'is_active': 'on'})
        karim = Customer.objects.get(name='Karim')
        self.assertEqual(karim.phone, '01811223344')
        self.assertRedirects(r, reverse('sales_customer_account', args=[karim.pk]))

    def test_customer_search_by_phone(self):
        r = self.get(self.sales_hb, 'customers_list')
        self.client.force_login(self.sales_hb)
        r = self.client.get(reverse('customers_list') + '?q=0171100')
        self.assertEqual(list(r.context['customers']), [self.customer])
