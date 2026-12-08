"""Stage 10: audit log and reversals (D-28)."""

from decimal import Decimal as D

from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from audit.models import AuditLog
from expenses import services as expense_services
from expenses.models import ExpenseCategory
from inventory import services as inventory_services
from inventory.models import Stock
from reports import services as report_services
from branches.models import Branch
from sales import services
from sales.models import CustomerLedgerEntry, SaleReturn
from sales.services import Line, ReturnLine, SaleError
from sales.tests.helpers import make_shop
from transfers import services as transfer_services


class Base(TestCase):
    def setUp(self):
        make_shop(self)

    def stock(self):
        return Stock.objects.get(branch=self.hb, product=self.product).quantity

    def last(self, action):
        return AuditLog.objects.filter(action=action).latest('pk')


class AuditTrailTests(Base):
    def test_sensitive_actions_are_logged_with_user_branch_and_reason(self):
        sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                    lines=[Line(self.product, 2)], payments=[('cash', D('100'))])
        e = self.last('sale.created')
        self.assertEqual((e.user, e.branch, e.description, e.details['total']), (self.sales_hb, self.hb,
                                                                                 sale.invoice_no, '500.00'))
        services.receive_payment(user=self.acc_hb, branch=self.hb, customer=self.customer, amount=D('50'),
                                 method='bkash')
        self.assertEqual(self.last('payment.received').user, self.acc_hb)
        inventory_services.adjust_stock(user=self.mgr_hb, branch=self.hb, product=self.product, change=-1,
                                        reason='Broken in shop')
        self.assertEqual(self.last('stock.adjusted').reason, 'Broken in shop')
        t = transfer_services.send_transfer(user=self.sales_hb, from_branch=self.hb, to_branch=self.sb1,
                                            items=[(self.product, 1)])
        transfer_services.reject_transfer(user=self.sales_sb1, transfer=t, reason='Not ordered')
        self.assertEqual((self.last('transfer.rejected').reason, self.last('transfer.rejected').branch),
                         ('Not ordered', self.sb1))
        rent = ExpenseCategory.objects.get(name='Rent')
        x = expense_services.create_expense(user=self.acc_hb, branch=self.hb, category=rent, amount=D('10'),
                                            spent_on=timezone.localdate(), method='cash')
        expense_services.reverse_expense(user=self.owner, expense=x, reason='Duplicate')
        self.assertEqual(self.last('expense.reversed').reason, 'Duplicate')
        expense_services.close_cash(user=self.sales_hb, branch=self.hb, date=timezone.localdate(),
                                    counted_cash=D('0'), opening_cash=D('0'))
        self.assertTrue(AuditLog.objects.filter(action='cash.closed').exists())

    def test_failed_action_leaves_no_entry(self):
        with self.assertRaises(inventory_services.StockError):
            inventory_services.adjust_stock(user=self.mgr_hb, branch=self.hb, product=self.product, change=-1000,
                                            reason='Too much')
        with self.assertRaises(Exception):
            services.create_sale(user=self.sales_hb, branch=self.hb, customer=None,
                                 lines=[Line(self.product, 1000)], payments=[('cash', D('250000'))])
        self.assertFalse(AuditLog.objects.filter(action__in=['stock.adjusted', 'sale.created']).exists())

    def test_entries_cannot_be_changed_or_deleted(self):
        inventory_services.adjust_stock(user=self.mgr_hb, branch=self.hb, product=self.product, change=1,
                                        reason='Found')
        entry = self.last('stock.adjusted')
        for action in (entry.save, entry.delete, AuditLog.objects.all().delete,
                       lambda: AuditLog.objects.update(reason='x')):
            with self.assertRaises(ValidationError):
                action()

    def test_logins_and_failed_logins(self):
        self.client.post(reverse('login'), {'username': 'owner', 'password': 'wrong'})
        failed = self.last('user.login_failed')
        self.assertEqual((failed.user, failed.description), (None, 'owner'))
        self.assertNotIn('wrong', str(failed.details) + failed.description)
        self.client.post(reverse('login'), {'username': 'owner', 'password': 'x'})
        self.assertEqual(self.last('user.login').user, self.owner)

    def test_login_ip_behind_proxy(self):
        # Without the setting, a client cannot fake its address with the header.
        self.client.post(reverse('login'), {'username': 'owner', 'password': 'wrong'},
                         HTTP_X_REAL_IP='9.9.9.9')
        self.assertEqual(self.last('user.login_failed').ip_address, '127.0.0.1')
        # Behind Nginx the real address comes from X-Real-IP.
        with self.settings(BEHIND_PROXY=True):
            self.client.post(reverse('login'), {'username': 'owner', 'password': 'wrong'},
                             HTTP_X_REAL_IP='203.0.113.7')
        self.assertEqual(self.last('user.login_failed').ip_address, '203.0.113.7')

    def test_product_price_change_is_logged(self):
        self.client.force_login(self.owner)
        p = self.product
        self.client.post(reverse('inventory_product_edit', args=(p.pk,)),
                         {'code': p.code, 'name': p.name, 'category': p.category_id, 'unit': p.unit,
                          'buying_price': '150.00', 'selling_price': '270.00', 'min_price': '200.00',
                          'is_active': 'on'})
        e = self.last('product.changed')
        self.assertEqual(e.details['selling_price'], ['250.00', '270.00'])

    def test_audit_page_owner_all_manager_own_others_403(self):
        services.create_sale(user=self.sales_sb1, branch=self.sb1, customer=None, lines=[Line(self.product, 1)],
                             payments=[('cash', D('250'))])
        def sales_seen(user):
            self.client.force_login(user)
            return [e.branch for e in self.client.get(reverse('audit_log'), {'action': 'sale'}).context['entries']]
        self.assertEqual(sales_seen(self.owner), [self.sb1])
        self.assertEqual(sales_seen(self.mgr_hb), [])
        for user in (self.acc_hb, self.sales_hb):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse('audit_log')).status_code, 403)


class SaleReversalTests(Base):
    def test_reverse_whole_sale_restocks_and_settles_money(self):
        sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                    lines=[Line(self.product, 3)], payments=[('cash', D('500'))])  # due 250
        services.create_return(user=self.owner, sale=sale, settlement='refund', refund_method='cash',
                               lines=[ReturnLine(sale.items.get(), D('1'))])                     # 1 back already
        ret = services.reverse_sale(user=self.mgr_hb, sale=sale, reason='Wrong customer', settlement='credit')
        self.assertTrue(ret.is_reversal)
        self.assertEqual(sale.reversal, ret)
        self.assertEqual(self.stock(), 100)
        self.assertEqual(services.amount_due(sale), 0)
        # Paid 500, kept no goods: 500 is now an advance.
        self.assertEqual(services.customer_balance(self.customer, self.hb), D('-500.00'))
        self.assertEqual(self.last('sale.reversed').reason, 'Wrong customer')
        with self.assertRaisesMessage(SaleError, 'already returned'):
            services.reverse_sale(user=self.owner, sale=sale, reason='again', settlement='credit')

    def test_only_owner_or_manager_with_reason_and_no_waiting_return(self):
        sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=None, lines=[Line(self.product, 2)],
                                    payments=[('cash', D('500'))])
        for user in (self.sales_hb, self.acc_hb, self.sales_sb1):
            with self.assertRaises(PermissionDenied):
                services.reverse_sale(user=user, sale=sale, reason='x', settlement='refund', refund_method='cash')
        with self.assertRaisesMessage(SaleError, 'reason'):
            services.reverse_sale(user=self.owner, sale=sale, reason=' ', settlement='refund', refund_method='cash')
        services.create_return(user=self.sales_hb, sale=sale, settlement='refund', refund_method='cash',
                               lines=[ReturnLine(sale.items.get(), D('1'))])
        with self.assertRaisesMessage(SaleError, 'waiting for approval'):
            services.reverse_sale(user=self.owner, sale=sale, reason='x', settlement='refund', refund_method='cash')

    def test_reverse_page(self):
        sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=None, lines=[Line(self.product, 1)],
                                    payments=[('cash', D('250'))])
        self.client.force_login(self.mgr_hb)
        self.assertContains(self.client.get(reverse('sales_detail', args=(sale.pk,))), 'Reverse sale')
        r = self.client.post(reverse('sales_reverse', args=(sale.pk,)),
                             {'reason': 'Test sale', 'settlement': 'refund', 'refund_method': 'cash'})
        self.assertRedirects(r, reverse('sales_detail', args=(sale.pk,)))
        self.assertContains(self.client.get(reverse('sales_detail', args=(sale.pk,))), 'Reversed')
        self.client.force_login(self.sales_hb)
        self.assertEqual(self.client.get(reverse('sales_reverse', args=(sale.pk,))).status_code, 403)


class PaymentReversalTests(Base):
    def test_reversed_payment_makes_invoices_due_again(self):
        sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                    lines=[Line(self.product, 2)])                           # due 500
        pay = services.receive_payment(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                       amount=D('600'), method='cash')                       # 500 + 100 advance
        services.reverse_payment(user=self.mgr_hb, payment=pay, reason='Cheque bounced')
        self.assertEqual(services.amount_due(sale), D('500.00'))
        self.assertEqual(services.unallocated(pay), 0)
        self.assertEqual(services.customer_balance(self.customer, self.hb), D('500.00'))
        line = CustomerLedgerEntry.objects.get(entry_type='payment_reversal')
        self.assertEqual(line.amount, D('600.00'))
        with self.assertRaisesMessage(SaleError, 'already reversed'):
            services.reverse_payment(user=self.owner, payment=pay, reason='again')
        # The next sale does not use the reversed advance.
        new = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                   lines=[Line(self.product, 1)])
        self.assertEqual(services.amount_due(new), D('250.00'))
        # Reports and cash closing take the money back out.
        m = report_services.money_received(branches=Branch.objects.filter(pk=self.hb.pk),
                                           start=timezone.localdate(), end=timezone.localdate())
        self.assertEqual(m['received'], 0)
        c = expense_services.close_cash(user=self.owner, branch=self.hb, date=timezone.localdate(),
                                        counted_cash=D('0'), opening_cash=D('0'))
        self.assertEqual(c.cash_received, 0)

    def test_rules(self):
        walk_in = services.create_sale(user=self.sales_hb, branch=self.hb, customer=None, lines=[Line(self.product, 1)],
                                       payments=[('cash', D('250'))])
        with self.assertRaisesMessage(SaleError, 'walk-in'):
            services.reverse_payment(user=self.owner, payment=walk_in.payments.get(), reason='x')
        sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                    lines=[Line(self.product, 1)], payments=[('cash', D('250'))])
        ret = services.create_return(user=self.owner, sale=sale, settlement='credit',
                                     lines=[ReturnLine(sale.items.get(), D('1'))])
        with self.assertRaisesMessage(SaleError, 'return credit'):
            services.reverse_payment(user=self.owner, payment=ret.credit_payments.get(), reason='x')
        with self.assertRaises(PermissionDenied):
            services.reverse_payment(user=self.acc_hb, payment=sale.payments.get(), reason='x')

    def test_reverse_payment_page(self):
        pay = services.receive_payment(user=self.sales_hb, branch=self.hb, customer=self.customer, amount=D('50'),
                                       method='cash')
        self.client.force_login(self.mgr_hb)
        self.assertContains(self.client.get(reverse('sales_customer_account', args=(self.customer.pk,))),
                            reverse('sales_payment_reverse', args=(pay.pk,)))
        r = self.client.post(reverse('sales_payment_reverse', args=(pay.pk,)), {'reason': 'Wrong customer'})
        self.assertRedirects(r, reverse('sales_customer_account', args=(self.customer.pk,)))
        self.assertTrue(pay.__class__.objects.get(pk=pay.pk).is_reversed)
