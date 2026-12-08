from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from branches.models import Branch


class DashboardTests(TestCase):
    def setUp(self):
        self.hb = Branch.objects.create(name='Head', code='HB', is_head=True)
        self.sb1 = Branch.objects.create(name='Sub 1', code='SB1')

    def test_dashboard_requires_login(self):
        r = self.client.get(reverse('dashboard'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_owner_sees_branch_count(self):
        owner = User.objects.create_user('owner', password='x', role=User.Role.OWNER)
        self.client.force_login(owner)
        self.assertEqual(self.client.get(reverse('dashboard')).context['branch_count'], 2)

    def test_salesman_counts_only_his_branch(self):
        sales = User.objects.create_user('s', password='x', role=User.Role.SALESMAN, branch=self.sb1)
        self.client.force_login(sales)
        r = self.client.get(reverse('dashboard'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context['branch_count'], 1)


from decimal import Decimal as D  # noqa: E402

from django.template import Context, Template  # noqa: E402

from sales import services as sale_services  # noqa: E402
from sales.services import Line  # noqa: E402
from sales.tests.helpers import make_shop  # noqa: E402
from transfers import services as transfer_services  # noqa: E402


class DashboardNumbersTests(TestCase):
    """KPI cards: today's figures, limited to what the user may see."""

    def setUp(self):
        make_shop(self)
        # Head branch: 2 x 250 = 500, 200 paid, 300 due. Sub 1: 250 paid in full.
        self.hb_sale = sale_services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                                 lines=[Line(self.product, 2)], payments=[('cash', D('200'))])
        sale_services.create_sale(user=self.sales_sb1, branch=self.sb1, customer=None,
                                  lines=[Line(self.product, 1)], payments=[('cash', D('250'))])

    def numbers(self, user):
        self.client.force_login(user)
        ctx = self.client.get(reverse('dashboard')).context
        return ctx['net_sales'], ctx['money_in'], ctx['dues'], ctx['invoices']

    def test_owner_sees_all_branches(self):
        self.assertEqual(self.numbers(self.owner), (D('750.00'), D('450.00'), D('300.00'), 2))

    def test_salesman_sees_only_his_own(self):
        self.assertEqual(self.numbers(self.sales_sb1), (D('250.00'), D('250.00'), D('0.00'), 1))

    def test_manager_sees_only_his_branch(self):
        self.assertEqual(self.numbers(self.mgr_hb), (D('500.00'), D('200.00'), D('300.00'), 1))

    def test_transfers_waiting_for_my_branch(self):
        transfer_services.send_transfer(user=self.owner, from_branch=self.hb, to_branch=self.sb1,
                                        items=[(self.product, 1)])
        self.client.force_login(self.sales_sb1)
        self.assertEqual(self.client.get(reverse('dashboard')).context['to_receive'], 1)
        self.client.force_login(self.sales_hb)
        self.assertEqual(self.client.get(reverse('dashboard')).context['to_receive'], 0)


class SearchTests(TestCase):
    def setUp(self):
        make_shop(self)
        self.sale = sale_services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                              lines=[Line(self.product, 1)], payments=[('cash', D('250'))])

    def test_exact_invoice_number_opens_it(self):
        self.client.force_login(self.owner)
        r = self.client.get(reverse('search'), {'q': self.sale.invoice_no.lower()})
        self.assertRedirects(r, reverse('sales_detail', args=[self.sale.pk]))

    def test_finds_customers_products_and_invoices(self):
        self.client.force_login(self.owner)
        ctx = self.client.get(reverse('search'), {'q': 'rahim'}).context
        self.assertEqual(list(ctx['customers']), [self.customer])
        self.assertEqual(list(ctx['sales']), [self.sale])
        ctx = self.client.get(reverse('search'), {'q': self.product.code}).context
        self.assertIn(self.product, ctx['products'])

    def test_other_branch_invoices_stay_hidden(self):
        self.client.force_login(self.sales_sb1)
        r = self.client.get(reverse('search'), {'q': self.sale.invoice_no})
        self.assertEqual(r.status_code, 200)            # no redirect to a sale he may not see
        self.assertEqual(list(r.context['sales']), [])

    def test_needs_login(self):
        self.assertEqual(self.client.get(reverse('search'), {'q': 'x'}).status_code, 302)


class PrintTests(TestCase):
    """Print buttons, and ?print=1 lists every row on one page."""

    def setUp(self):
        make_shop(self)
        for _ in range(51):                          # more than one page (50 per page)
            sale_services.create_sale(user=self.sales_hb, branch=self.hb, customer=None,
                                      lines=[Line(self.pipe, 1)], payments=[('cash', D('20'))])
        self.client.force_login(self.owner)

    def test_sales_list_print_all(self):
        r = self.client.get(reverse('sales_list'))
        self.assertEqual(len(r.context['sales']), 50)
        self.assertContains(r, 'Print all 51')
        r = self.client.get(reverse('sales_list'), {'print': '1'})
        self.assertEqual(len(r.context['sales']), 51)
        self.assertNotContains(r, 'Print all')

    def test_print_buttons_on_requested_pages(self):
        for url in [reverse('reports_sales'), reverse('reports_profit'), reverse('expenses_list'),
                    reverse('audit_log'), reverse('sales_customer_account', args=[self.customer.pk]),
                    reverse('sales_returns')]:
            self.assertContains(self.client.get(url), 'data-action="print"', msg_prefix=url)

    def test_audit_print_all(self):
        r = self.client.get(reverse('audit_log'), {'print': '1'})
        self.assertFalse(r.context['is_paginated'])


class UiTagTests(TestCase):
    def render(self, text, **ctx):
        return Template('{% load ui %}' + text).render(Context(ctx))

    def test_chip_tone_and_label(self):
        html = self.render('{% chip "Paid" %}')
        self.assertIn('chip-success', html)
        self.assertIn('Paid', html)
        self.assertIn('chip-transit', self.render('{% chip "In transit" %}'))
        self.assertIn('chip-info', self.render('{% chip "Something else" %}'))

    def test_money_and_icon(self):
        self.assertEqual(self.render('{{ v|money }}', v=D('1234567.5')), '1,234,567.50')
        self.assertIn('<svg class="icon"', self.render('{% icon "search" %}'))
        self.assertEqual(self.render('{% icon "../secret" %}'), '')
