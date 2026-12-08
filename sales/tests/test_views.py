"""Sales, customer and payment pages."""

from decimal import Decimal as D

from django.test import TestCase
from django.urls import reverse

from audit.models import AuditLog

from customers.models import Customer
from inventory.models import Stock
from sales import services
from sales.models import Sale, SaleReturn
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

    def test_unknown_phone_without_name_shows_error(self):
        self.client.force_login(self.sales_hb)
        r = self.client.post(reverse('sales_create'), self.sale_data(customer_phone='01999999999'))
        self.assertContains(r, 'Type the name to add the customer')
        self.assertFalse(Customer.objects.filter(phone='01999999999').exists())

    def test_new_customer_added_with_the_sale(self):
        # Owner request 2026-12-08 (D-31): name + optional email, added on "Save sale".
        self.client.force_login(self.sales_hb)
        r = self.client.post(reverse('sales_create'), self.sale_data(
            customer_phone='01999-999999', customer_name='Karim', customer_email='karim@example.com'))
        sale = Sale.objects.latest('pk')
        self.assertRedirects(r, reverse('sales_detail', args=[sale.pk]))
        new = Customer.objects.get(phone='01999999999')
        self.assertEqual((new.name, new.email, sale.customer), ('Karim', 'karim@example.com', new))
        self.assertEqual(services.amount_due(sale), D('150.00'))     # due on the new customer's account
        self.assertTrue(AuditLog.objects.filter(action='customer.create', object_id=str(new.pk)).exists())

    def test_existing_phone_keeps_existing_customer(self):
        self.client.force_login(self.sales_hb)
        self.client.post(reverse('sales_create'), self.sale_data(customer_name='Other name'))
        self.customer.refresh_from_db()
        self.assertEqual(Sale.objects.latest('pk').customer, self.customer)
        self.assertNotEqual(self.customer.name, 'Other name')
        self.assertEqual(Customer.objects.count(), 1)

    def test_failed_sale_adds_no_customer(self):
        self.client.force_login(self.sales_hb)
        r = self.client.post(reverse('sales_create'), self.sale_data(
            customer_phone='01888888888', customer_name='Nobody', **{'lines-0-unit_price': '150'}))
        self.assertContains(r, 'below the minimum price')
        self.assertFalse(Customer.objects.filter(phone='01888888888').exists())

    def test_name_without_phone_shows_error(self):
        self.client.force_login(self.sales_hb)
        r = self.client.post(reverse('sales_create'), self.sale_data(customer_phone='', customer_name='Karim'))
        self.assertContains(r, 'Type the phone number too')

    def test_customer_lookup(self):
        self.client.force_login(self.sales_hb)
        found = self.client.get(reverse('customers_lookup'), {'phone': '01711-000000'}).json()
        self.assertEqual((found['found'], found['name']), (True, self.customer.name))
        self.assertEqual(self.client.get(reverse('customers_lookup'), {'phone': '0100'}).json(), {'found': False})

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


class ReceiptTests(TestCase):
    """Stage 6: customer receipt and optional office copy, printed on demand."""

    def setUp(self):
        make_shop(self)

    def receipt(self, user, sale, copy):
        self.client.force_login(user)
        return self.client.get(reverse('sales_receipt', args=(sale.pk, copy)))

    def test_both_copies_open_for_every_role_at_the_branch(self):
        sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                    lines=[Line(self.product, 2)], payments=[('cash', D('100'))])
        for user in (self.owner, self.mgr_hb, self.acc_hb, self.sales_hb):
            for copy, label in (('customer', 'Customer copy'), ('office', 'Office copy')):
                r = self.receipt(user, sale, copy)
                self.assertEqual(r.status_code, 200, (user.role, copy))
                self.assertContains(r, label)
                self.assertContains(r, sale.invoice_no)

    def test_receipt_never_prints_by_itself(self):
        sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=None,
                                    lines=[Line(self.product, 1)], payments=[('cash', D('250'))])
        r = self.receipt(self.sales_hb, sale, 'customer')
        self.assertContains(r, 'onclick="window.print()"')
        self.assertEqual(r.content.decode().count('window.print'), 1)  # only behind the button
        self.assertContains(r, 'Walk-in customer')

    def test_invoice_page_has_both_print_buttons(self):
        sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=None,
                                    lines=[Line(self.product, 1)], payments=[('cash', D('250'))])
        self.client.force_login(self.sales_hb)
        r = self.client.get(reverse('sales_detail', args=(sale.pk,)))
        self.assertContains(r, reverse('sales_receipt', args=(sale.pk, 'customer')))
        self.assertContains(r, reverse('sales_receipt', args=(sale.pk, 'office')))

    def test_other_branch_and_unknown_copy_get_404(self):
        sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=None,
                                    lines=[Line(self.product, 1)], payments=[('cash', D('250'))])
        self.assertEqual(self.receipt(self.sales_sb1, sale, 'customer').status_code, 404)
        self.assertEqual(self.receipt(self.sales_hb, sale, 'shop').status_code, 404)

    def test_receipt_shows_free_item_discounts_and_due(self):
        sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                    lines=[Line(self.product, 2), Line(self.pipe, D('1.5'), is_free=True)],
                                    payments=[('bkash', D('300'))])
        r = self.receipt(self.sales_hb, sale, 'customer')
        self.assertContains(r, '(Free)')
        self.assertContains(r, 'Received by bKash')
        self.assertEqual(r.context['paid'], D('300.00'))
        self.assertEqual(r.context['due'], D('200.00'))
        self.assertEqual(r.context['other_paid'], 0)

    def test_receipt_splits_money_between_this_invoice_advance_and_old_due(self):
        # Old invoice leaves a due of 100; a later payment of 300 pays it and leaves an advance of 200.
        old = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                   lines=[Line(self.product, 1)], payments=[('cash', D('150'))])  # due 100
        services.receive_payment(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                 amount=D('300'), method='cash')  # pays 100, advance 200
        sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                    lines=[Line(self.product, 2)], payments=[('cash', D('400'))])
        self.assertEqual(services.amount_paid(old), D('250.00'))
        r = self.receipt(self.sales_hb, sale, 'customer')
        # Total 500: 200 from the advance, 300 of today's 400; 100 left as advance.
        self.assertEqual(r.context['other_paid'], D('200.00'))
        self.assertEqual(r.context['received_not_for_this_invoice'], D('100.00'))
        self.assertEqual(r.context['due'], D('0.00'))


class PaymentReceiptTests(TestCase):
    """Receipt for money received on the customer account page (old dues / advance)."""

    def setUp(self):
        make_shop(self)
        self.sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                         lines=[Line(self.product, 2)], payments=[('cash', D('100'))])  # due 400
        self.payment = services.receive_payment(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                                amount=D('500'), method='nagad')  # 400 to invoice, 100 advance

    def receipt(self, user, payment, copy='customer'):
        self.client.force_login(user)
        return self.client.get(reverse('sales_payment_receipt', args=(payment.pk, copy)))

    def test_shows_what_the_payment_paid_and_the_advance_left(self):
        r = self.receipt(self.sales_hb, self.payment)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Customer copy')
        self.assertContains(r, self.sale.invoice_no)
        self.assertContains(r, 'Kept as advance')
        self.assertEqual(r.context['advance_left'], D('100.00'))
        self.assertEqual(r.context['balance'], D('-100.00'))
        self.assertContains(r, '100.00 advance')
        self.assertEqual(r.content.decode().count('window.print'), 1)  # only behind the button

    def test_office_copy_and_every_role_at_the_branch(self):
        for user in (self.owner, self.mgr_hb, self.acc_hb, self.sales_hb):
            self.assertContains(self.receipt(user, self.payment, 'office'), 'Office copy')

    def test_other_branch_unknown_copy_and_sale_payments_get_404(self):
        self.assertEqual(self.receipt(self.sales_sb1, self.payment).status_code, 404)
        self.assertEqual(self.receipt(self.sales_hb, self.payment, 'shop').status_code, 404)
        with_sale = self.sale.payments.get()
        self.assertEqual(self.receipt(self.sales_hb, with_sale).status_code, 404)  # on the sale's receipt

    def test_customer_account_links_to_the_receipt(self):
        self.client.force_login(self.sales_hb)
        r = self.client.get(reverse('sales_customer_account', args=(self.customer.pk,)))
        self.assertContains(r, reverse('sales_payment_receipt', args=(self.payment.pk, 'customer')))
        self.assertContains(r, reverse('sales_payment_receipt', args=(self.payment.pk, 'office')))
        self.assertNotContains(r, reverse('sales_payment_receipt', args=(self.sale.payments.get().pk, 'customer')))


class ReturnPageTests(TestCase):
    """Stage 7 pages: return form, list, detail, approve/reject, receipt."""

    def setUp(self):
        make_shop(self)
        self.sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                         lines=[Line(self.product, 2)], payments=[('cash', D('500'))])

    def post_return(self, user, **overrides):
        data = {'settlement': 'credit', 'refund_method': '', 'customer_phone': '', 'note': 'Leaking',
                'lines-TOTAL_FORMS': '1', 'lines-INITIAL_FORMS': '1',
                'lines-0-quantity': '1', 'lines-0-condition': 'restock'}
        data.update(overrides)
        self.client.force_login(user)
        return self.client.post(reverse('sales_return_create', args=(self.sale.pk,)), data)

    def test_salesman_return_waits_then_manager_approves_and_prints(self):
        r = self.post_return(self.sales_hb)
        ret = SaleReturn.objects.get()
        self.assertRedirects(r, reverse('sales_return_detail', args=(ret.pk,)))
        self.assertEqual(ret.status, 'pending')
        self.assertEqual(Stock.objects.get(branch=self.hb, product=self.product).quantity, 98)
        # Salesman sees no approve button and cannot post an approval.
        page = self.client.get(reverse('sales_return_detail', args=(ret.pk,)))
        self.assertNotContains(page, 'Approve return')
        r = self.client.post(reverse('sales_return_decide', args=(ret.pk, 'approve')))
        self.assertEqual(r.status_code, 403)
        # Receipt only after approval.
        self.assertEqual(self.client.get(reverse('sales_return_receipt', args=(ret.pk, 'customer'))).status_code, 404)
        self.client.force_login(self.mgr_hb)
        self.assertContains(self.client.get(reverse('sales_return_detail', args=(ret.pk,))), 'Approve return')
        self.client.post(reverse('sales_return_decide', args=(ret.pk, 'approve')))
        ret.refresh_from_db()
        self.assertEqual(ret.status, 'approved')
        self.assertEqual(Stock.objects.get(branch=self.hb, product=self.product).quantity, 99)
        r = self.client.get(reverse('sales_return_receipt', args=(ret.pk, 'customer')))
        self.assertContains(r, 'Return receipt')
        self.assertContains(r, 'Kept as credit')

    def test_reject_needs_a_reason(self):
        self.post_return(self.sales_hb)
        ret = SaleReturn.objects.get()
        self.client.force_login(self.mgr_hb)
        self.client.post(reverse('sales_return_decide', args=(ret.pk, 'reject')), {'reason': ''})
        ret.refresh_from_db()
        self.assertEqual(ret.status, 'pending')
        self.client.post(reverse('sales_return_decide', args=(ret.pk, 'reject')), {'reason': 'Used'})
        ret.refresh_from_db()
        self.assertEqual(ret.status, 'rejected')

    def test_owner_refund_is_approved_at_once_and_errors_are_shown(self):
        r = self.post_return(self.owner, settlement='refund')
        self.assertContains(r, 'Choose how the money is given back')
        r = self.post_return(self.owner, settlement='refund', refund_method='cash')
        self.assertEqual(SaleReturn.objects.get().refunded, D('250.00'))
        r = self.post_return(self.owner, **{'lines-0-quantity': '5'})
        self.assertContains(r, 'can still be returned')

    def test_exchange_opens_new_sale_and_credit_pays_for_it(self):
        # D-32: exchange = return kept as credit, then a new sale for the other items.
        r = self.post_return(self.mgr_hb, settlement='exchange')
        ret = SaleReturn.objects.get()
        self.assertTrue(ret.is_exchange)
        self.assertEqual((ret.status, ret.settlement, ret.credited), ('approved', 'credit', D('250.00')))
        self.assertTrue(r['Location'].startswith(reverse('sales_create')))
        page = self.client.get(r['Location'])
        self.assertContains(page, f'Exchange for return {ret.number}')
        self.assertEqual(page.context['form'].initial['branch'], self.hb.pk)
        self.assertEqual(page.context['exchange_advance'], D('250.00'))
        # New items worth 4 x 20 (pipe) = 80: paid by the credit, 170 stays as credit.
        sale = services.create_sale(user=self.mgr_hb, branch=self.hb, customer=self.customer,
                                    lines=[Line(self.pipe, 4)], payments=[])
        self.assertEqual(services.amount_due(sale), D('0.00'))
        self.assertEqual(services.customer_balance(self.customer, self.hb), D('-170.00'))

    def test_salesman_exchange_waits_then_button_appears(self):
        self.post_return(self.sales_hb, settlement='exchange')
        ret = SaleReturn.objects.get()
        page = self.client.get(reverse('sales_return_detail', args=(ret.pk,)))
        self.assertNotContains(page, 'Make exchange sale</a>')
        services.approve_return(user=self.mgr_hb, sale_return=ret)
        page = self.client.get(reverse('sales_return_detail', args=(ret.pk,)))
        self.assertContains(page, 'Make exchange sale')

    def test_walk_in_exchange_adds_the_customer(self):
        walk_in = services.create_sale(user=self.sales_hb, branch=self.hb, customer=None,
                                       lines=[Line(self.product, 1)], payments=[('cash', D('250'))])
        self.sale = walk_in
        r = self.post_return(self.owner, settlement='exchange', customer_phone='01555000111')
        self.assertContains(r, 'Type the name')
        self.assertFalse(SaleReturn.objects.exists())
        self.post_return(self.owner, settlement='exchange', customer_phone='01555000111', customer_name='Walk Kumar')
        ret = SaleReturn.objects.get()
        self.assertEqual((ret.customer.name, ret.credited), ('Walk Kumar', D('250.00')))

    def test_exchange_flag_needs_credit(self):
        from django.db import IntegrityError, transaction
        ret = services.create_return(user=self.owner, sale=self.sale, settlement='refund', refund_method='cash',
                                     lines=[services.ReturnLine(self.sale.items.get(), 1, 'restock')])
        with self.assertRaises(IntegrityError), transaction.atomic():
            SaleReturn.objects.filter(pk=ret.pk).update(is_exchange=True)

    def test_start_page_finds_the_invoice(self):
        self.client.force_login(self.sales_hb)
        r = self.client.get(reverse('sales_return_start'), {'q': self.sale.invoice_no})
        self.assertRedirects(r, reverse('sales_return_create', args=(self.sale.pk,)))
        r = self.client.get(reverse('sales_return_start'), {'q': self.customer.phone})
        self.assertEqual(list(r.context['sales']), [self.sale])
        self.client.force_login(self.sales_sb1)          # another branch: not found
        r = self.client.get(reverse('sales_return_start'), {'q': self.sale.invoice_no})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(list(r.context['sales']), [])
        self.client.force_login(self.acc_hb)             # accountants do not take returns
        self.assertEqual(self.client.get(reverse('sales_return_start')).status_code, 403)

    def test_who_can_open_the_return_page(self):
        url = reverse('sales_return_create', args=(self.sale.pk,))
        for user, code in ((self.acc_hb, 403), (self.sales_sb1, 404), (self.sales_hb, 200)):
            self.client.force_login(user)
            self.assertEqual(self.client.get(url).status_code, code, user.role)

    def test_list_invoice_and_account_show_the_return(self):
        sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                    lines=[Line(self.product, 2)], payments=[('cash', D('100'))])  # due 400
        ret = services.create_return(user=self.owner, sale=sale, settlement='refund', refund_method='cash',
                                     lines=[services.ReturnLine(sale.items.get(), D('1'))])
        self.client.force_login(self.acc_hb)
        self.assertContains(self.client.get(reverse('sales_returns')), ret.number)
        r = self.client.get(reverse('sales_list'))
        self.assertEqual({s.pk: s.due for s in r.context['sales']}[sale.pk], D('150.00'))
        r = self.client.get(reverse('sales_detail', args=(sale.pk,)))
        self.assertEqual(r.context['due'], D('150.00'))
        self.assertContains(r, ret.number)
        self.assertContains(self.client.get(reverse('sales_customer_account', args=(self.customer.pk,))), ret.number)
