"""Stage 9: reports reconcile with the saved records (D-27)."""

from decimal import Decimal as D

from django.db.models import Sum
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from branches.models import Branch
from expenses import services as expense_services
from expenses.models import ExpenseCategory
from reports import services
from sales import services as sales
from sales.models import CustomerLedgerEntry, CustomerPayment, Sale
from sales.services import AMOUNT, Discount, Line, ReturnLine
from sales.tests.helpers import make_shop

TODAY = timezone.localdate


class Base(TestCase):
    def setUp(self):
        make_shop(self)
        # product: sell 250, cost 150 (reference price). pipe: sell 20/m, cost 12/m.
        self.s1 = sales.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                    lines=[Line(self.product, 4), Line(self.pipe, 10, is_free=True)],
                                    invoice_discount=Discount(AMOUNT, D('100')),
                                    payments=[('cash', D('500')), ('bkash', D('300'))])      # total 900, due 100
        self.s2 = sales.create_sale(user=self.mgr_hb, branch=self.hb, customer=None,
                                    lines=[Line(self.product, 1)], payments=[('cash', D('250'))])
        self.s3 = sales.create_sale(user=self.sales_sb1, branch=self.sb1, customer=None,
                                    lines=[Line(self.product, 2)], payments=[('nagad', D('500'))])
        # Returns at HB: 1 filter back to stock (refund), 1 damaged (credit).
        item = self.s1.items.get(product=self.product)
        self.r1 = sales.create_return(user=self.owner, sale=self.s1, settlement='refund', refund_method='cash',
                                      lines=[ReturnLine(item, D('1'))])
        self.r2 = sales.create_return(user=self.owner, sale=self.s1, settlement='credit',
                                      lines=[ReturnLine(item, D('1'), 'damaged')])
        self.hb_only = Branch.objects.filter(pk=self.hb.pk)
        self.args = dict(start=TODAY(), end=TODAY())


class SalesReportTests(Base):
    def test_totals_match_the_saved_records_and_the_ledger(self):
        t = services.sales_report(branches=self.hb_only, **self.args)['totals']
        self.assertEqual(t['invoices'], 2)
        self.assertEqual(t['net_sales'], D('1150.00'))                       # 900 + 250
        self.assertEqual(t['net_sales'], Sale.objects.filter(branch=self.hb).aggregate(s=Sum('total'))['s'])
        customer_sales = CustomerLedgerEntry.objects.filter(branch=self.hb, entry_type='sale').aggregate(
            s=Sum('amount'))['s']
        self.assertEqual(t['net_sales'], customer_sales + self.s2.total)     # ledger + walk-in
        self.assertEqual(t['discounts'], D('300.00'))                        # free pipe 200 + invoice 100
        self.assertEqual(t['returns'], self.r1.credit_total + self.r2.credit_total)
        self.assertEqual(t['returns'], D('450.00'))                          # 2 x 225 (invoice discount shared)
        # Cost: 5 filters x 150 + 10 m x 12 = 870, less 1 filter back to stock (damaged stays) = 720.
        self.assertEqual(t['cost'], D('720.00'))
        self.assertEqual(t['gross_profit'], D('1150.00') - D('450.00') - D('720.00'))

    def test_all_branches_and_grouping(self):
        t = services.sales_report(branches=Branch.objects.all(), **self.args)['totals']
        self.assertEqual(t['net_sales'], D('1650.00'))
        rows = services.sales_report(branches=Branch.objects.all(), group='month', **self.args)['rows']
        self.assertEqual([r['period'] for r in rows], [TODAY().replace(day=1)])

    def test_salesman_sees_only_own_sales(self):
        t = services.sales_report(branches=self.hb_only, salesman=self.sales_hb, **self.args)['totals']
        self.assertEqual((t['invoices'], t['net_sales']), (1, D('900.00')))

    def test_money_received_by_method_leaves_out_return_credits(self):
        m = services.money_received(branches=self.hb_only, **self.args)
        by = {r['method']: r for r in m['rows']}
        self.assertEqual((by['Cash']['received'], by['Cash']['refunded']), (D('750.00'), D('125.00')))  # 225 less the 100 due
        self.assertEqual(by['bKash']['received'], D('300.00'))
        self.assertNotIn('Return credit', by)
        real = CustomerPayment.objects.filter(branch=self.hb).exclude(method='return_credit').aggregate(
            s=Sum('amount'))['s']
        self.assertEqual(m['received'], real)

    def test_empty_period(self):
        r = services.sales_report(branches=self.hb_only, start=TODAY().replace(year=2000), end=TODAY().replace(year=2000))
        self.assertEqual((r['rows'], r['totals']['net_sales']), ([], 0))


class ProfitReportTests(Base):
    def setUp(self):
        super().setUp()
        rent = ExpenseCategory.objects.get(name='Rent')
        for branch, amount in ((self.hb, '100'), (None, '40'), (self.sb1, '7')):
            expense_services.create_expense(user=self.owner, branch=branch, category=rent, amount=D(amount),
                                            spent_on=TODAY(), method='cash')
        wrong = expense_services.create_expense(user=self.owner, branch=self.hb, category=rent, amount=D('999'),
                                                spent_on=TODAY(), method='cash')
        expense_services.reverse_expense(user=self.owner, expense=wrong, reason='Typo')

    def test_net_profit_is_gross_profit_minus_expenses(self):
        p = services.profit_report(branches=self.hb_only, **self.args)
        self.assertEqual(p['expenses']['total'], D('100.00'))               # reversed one left out
        self.assertEqual(p['net_profit'], p['sales']['gross_profit'] - D('100.00'))

    def test_head_office_expenses_only_when_asked(self):
        p = services.profit_report(branches=Branch.objects.all(), head_office=True, **self.args)
        self.assertEqual(p['expenses']['total'], D('147.00'))


class PageTests(Base):
    def get(self, user, name, **params):
        self.client.force_login(user)
        return self.client.get(reverse(name), params)

    def test_owner_sees_both_reports(self):
        r = self.get(self.owner, 'reports_sales')
        self.assertEqual(r.context['report']['totals']['net_sales'], D('1650.00'))
        self.assertContains(r, 'Gross profit')
        r = self.get(self.owner, 'reports_profit')
        self.assertTrue(r.context['head_office'])

    def test_salesman_sees_only_his_sales_without_profit(self):
        r = self.get(self.sales_hb, 'reports_sales', branch='', start=TODAY().isoformat(), end=TODAY().isoformat())
        self.assertEqual(r.context['report']['totals']['net_sales'], D('900.00'))
        self.assertNotContains(r, 'Gross profit')
        self.assertEqual(self.get(self.sales_hb, 'reports_profit').status_code, 403)

    def test_manager_and_accountant_see_only_their_branches(self):
        r = self.get(self.acc_hb, 'reports_sales')
        self.assertEqual(r.context['report']['totals']['net_sales'], D('1150.00'))
        r = self.get(self.mgr_hb, 'reports_sales', branch=str(self.sb1.pk), start=TODAY().isoformat(),
                     end=TODAY().isoformat())
        self.assertNotIn('report', r.context)                               # SB1 is not a valid choice

    def test_bad_dates_are_refused(self):
        r = self.get(self.owner, 'reports_sales', start=TODAY().isoformat(), end='2000-01-01')
        self.assertContains(r, 'must be on or before')
