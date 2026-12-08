"""Stage 7: returns and exchanges (D-25). Owner answers, 2026-12-08:
money back or kept as credit (credit pays dues first), damaged items allowed,
only at the selling branch, a salesman's return needs Owner/Manager approval,
no time limit, value = what the customer paid (a free item is worth 0)."""

import threading
from decimal import Decimal as D

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase

from customers.models import Customer
from inventory import services as inventory_services
from inventory.models import Stock, StockMovement
from sales import services
from sales.models import RETURN_CREDIT, CustomerLedgerEntry, CustomerPayment, SaleReturn
from sales.services import PERCENT, Discount, Line, ReturnLine, SaleError
from .helpers import make_shop

REFUND, CREDIT = SaleReturn.Settlement.REFUND, SaleReturn.Settlement.CREDIT
DAMAGED = 'damaged'


class ReturnTestBase(TestCase):
    def setUp(self):
        make_shop(self)

    def stock(self, product=None, branch=None):
        return Stock.objects.get(branch=branch or self.hb, product=product or self.product).quantity

    def balance(self, customer=None, branch=None):
        return services.customer_balance(customer or self.customer, branch or self.hb)

    def sell(self, qty=2, paid='500', customer='default', **kwargs):
        customer = self.customer if customer == 'default' else customer
        payments = [('cash', D(paid))] if D(paid) else []
        return services.create_sale(user=self.sales_hb, branch=self.hb, customer=customer,
                                    lines=[Line(self.product, qty)], payments=payments, **kwargs)

    def item(self, sale, product=None):
        return sale.items.get(product=product or self.product)

    def give_back(self, sale, qty=1, settlement=CREDIT, user=None, **kwargs):
        kwargs.setdefault('refund_method', 'cash' if settlement == REFUND else '')
        lines = kwargs.pop('lines', None) or [ReturnLine(self.item(sale), D(qty))]
        return services.create_return(user=user or self.owner, sale=sale, lines=lines,
                                      settlement=settlement, **kwargs)


class ReturnMoneyTests(ReturnTestBase):
    def test_paid_sale_kept_as_credit_becomes_an_advance_and_pays_the_next_sale(self):
        sale = self.sell(qty=2, paid='500')                   # total 500, paid in full
        ret = self.give_back(sale, qty=1, settlement=CREDIT)
        self.assertEqual(ret.status, SaleReturn.Status.APPROVED)
        self.assertEqual((ret.credit_total, ret.applied_to_invoice, ret.credited), (D('250'), 0, D('250')))
        self.assertEqual(self.stock(), 99)                     # 100 - 2 + 1
        self.assertEqual(self.balance(), D('-250.00'))         # advance
        credit = CustomerPayment.objects.get(sale_return=ret)
        self.assertEqual((credit.method, credit.amount), (RETURN_CREDIT, D('250.00')))
        # Exchange: the new sale uses the credit automatically; customer pays the difference.
        new = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                   lines=[Line(self.pipe, 20)], payments=[('cash', D('150'))])  # 400
        self.assertEqual(services.amount_due(new), 0)
        self.assertEqual(self.balance(), D('0.00'))

    def test_paid_sale_refunded(self):
        sale = self.sell(qty=2, paid='500')
        ret = self.give_back(sale, qty=1, settlement=REFUND, refund_method='bkash')
        self.assertEqual((ret.refunded, ret.credited, ret.refund_method), (D('250'), 0, 'bkash'))
        self.assertEqual(self.balance(), D('0.00'))
        self.assertFalse(CustomerLedgerEntry.objects.filter(entry_type='return').exists())

    def test_unpaid_sale_return_lowers_that_invoice_due_first(self):
        sale = self.sell(qty=2, paid='100')                    # due 400
        ret = self.give_back(sale, qty=1, settlement=REFUND)
        self.assertEqual((ret.applied_to_invoice, ret.refunded), (D('250'), 0))
        self.assertEqual(services.amount_due(sale), D('150.00'))
        self.assertEqual(self.balance(), D('150.00'))
        line = CustomerLedgerEntry.objects.get(sale_return=ret)
        self.assertEqual((line.entry_type, line.amount), ('return', D('-250.00')))

    def test_return_worth_more_than_the_due_splits(self):
        sale = self.sell(qty=2, paid='400')                    # due 100
        ret = self.give_back(sale, qty=2, settlement=REFUND)
        self.assertEqual((ret.applied_to_invoice, ret.refunded), (D('100'), D('400')))
        self.assertEqual(services.amount_due(sale), 0)
        self.assertEqual(self.balance(), D('0.00'))
        self.assertEqual(self.stock(), 100)

    def test_credit_pays_other_dues_at_the_branch_before_becoming_advance(self):
        old = self.sell(qty=1, paid='50')                      # old due 200
        paid = self.sell(qty=2, paid='500')
        ret = self.give_back(paid, qty=1, settlement=CREDIT)   # credit 250
        self.assertEqual(services.amount_due(old), 0)
        self.assertEqual(services.unallocated(CustomerPayment.objects.get(sale_return=ret)), D('50.00'))
        self.assertEqual(self.balance(), D('-50.00'))

    def test_invoice_discount_is_shared_and_a_full_return_gives_back_exactly_the_total(self):
        sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                    lines=[Line(self.product, 3), Line(self.pipe, D('2.5'))],
                                    invoice_discount=Discount(PERCENT, D('7')), payments=[('cash', D('744'))])
        self.assertEqual(sale.total, D('744.00'))              # (750 + 50) - 56
        first = self.give_back(sale, lines=[ReturnLine(self.item(sale), D('1'))], settlement=REFUND)
        self.assertEqual(first.credit_total, D('232.50'))      # 697.50 / 3
        rest = self.give_back(sale, settlement=REFUND, lines=[ReturnLine(self.item(sale), D('2')),
                                                               ReturnLine(self.item(sale, self.pipe), D('2.5'))])
        self.assertEqual(first.credit_total + rest.credit_total, sale.total)

    def test_free_item_is_worth_nothing_but_goes_back_to_stock(self):
        sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                    lines=[Line(self.product, 1), Line(self.pipe, 5, is_free=True)],
                                    payments=[('cash', D('250'))])
        ret = self.give_back(sale, settlement=REFUND, lines=[ReturnLine(self.item(sale, self.pipe), D('5'))])
        self.assertEqual(ret.credit_total, 0)
        self.assertEqual(self.stock(self.pipe), 500)

    def test_damaged_items_do_not_go_back_to_stock(self):
        sale = self.sell(qty=2, paid='500')
        ret = self.give_back(sale, settlement=REFUND, lines=[ReturnLine(self.item(sale), D('1'), DAMAGED)])
        self.assertEqual(ret.refunded, D('250'))
        self.assertEqual(self.stock(), 98)
        self.assertFalse(StockMovement.objects.filter(movement_type='return').exists())


class WalkInReturnTests(ReturnTestBase):
    def test_walk_in_refund(self):
        sale = self.sell(qty=1, paid='250', customer=None)
        ret = self.give_back(sale, settlement=REFUND)
        self.assertEqual((ret.refunded, ret.customer), (D('250'), None))

    def test_walk_in_credit_needs_a_customer_who_then_has_the_advance(self):
        sale = self.sell(qty=1, paid='250', customer=None)
        with self.assertRaisesMessage(SaleError, 'walk-in'):
            self.give_back(sale, settlement=CREDIT)
        other = Customer.objects.create(name='Karim', phone='01811000000')
        ret = self.give_back(sale, settlement=CREDIT, customer=other)
        self.assertEqual(ret.credited, D('250'))
        self.assertEqual(self.balance(other), D('-250.00'))


class ReturnLimitTests(ReturnTestBase):
    def test_cannot_return_more_than_sold_counting_waiting_returns(self):
        sale = self.sell(qty=2, paid='500')
        self.give_back(sale, qty=1, user=self.sales_hb)        # waiting
        with self.assertRaisesMessage(SaleError, 'Only 1 of F-01 can still be returned'):
            self.give_back(sale, qty=2)
        self.give_back(sale, qty=1)
        with self.assertRaises(SaleError):
            self.give_back(sale, qty=1)

    def test_rejected_return_frees_the_quantity(self):
        sale = self.sell(qty=1, paid='250')
        ret = self.give_back(sale, qty=1, user=self.sales_hb)
        services.reject_return(user=self.mgr_hb, sale_return=ret, reason='Box opened and used')
        self.assertEqual(self.give_back(sale, qty=1).status, 'approved')

    def test_item_must_come_from_this_invoice_and_be_listed_once(self):
        a, b = self.sell(qty=1, paid='250'), self.sell(qty=1, paid='250')
        with self.assertRaisesMessage(SaleError, 'from this invoice'):
            self.give_back(a, lines=[ReturnLine(self.item(b), D('1'))])
        with self.assertRaisesMessage(SaleError, 'listed twice'):
            self.give_back(a, lines=[ReturnLine(self.item(a), D('1')), ReturnLine(self.item(a), D('1'))])

    def test_pieces_must_be_whole_and_refund_needs_a_method(self):
        sale = self.sell(qty=2, paid='500')
        with self.assertRaises(Exception):
            self.give_back(sale, qty='0.5')
        with self.assertRaisesMessage(SaleError, 'given back'):
            self.give_back(sale, settlement=REFUND, refund_method='')


class ReturnApprovalTests(ReturnTestBase):
    def test_salesman_return_waits_and_changes_nothing(self):
        sale = self.sell(qty=2, paid='500')
        ret = self.give_back(sale, qty=1, user=self.sales_hb)
        self.assertEqual(ret.status, SaleReturn.Status.PENDING)
        self.assertEqual(ret.credit_total, D('250'))
        self.assertEqual(self.stock(), 98)
        self.assertEqual(self.balance(), 0)
        services.approve_return(user=self.mgr_hb, sale_return=ret)
        ret.refresh_from_db()
        self.assertEqual((ret.status, ret.decided_by), (SaleReturn.Status.APPROVED, self.mgr_hb))
        self.assertEqual(self.stock(), 99)
        self.assertEqual(self.balance(), D('-250.00'))

    def test_only_owner_or_manager_of_the_branch_can_decide(self):
        sale = self.sell(qty=2, paid='500')
        ret = self.give_back(sale, qty=1, user=self.sales_hb)
        for user in (self.sales_hb, self.acc_hb, self.sales_sb1):
            with self.assertRaises(PermissionDenied):
                services.approve_return(user=user, sale_return=ret)
        services.approve_return(user=self.owner, sale_return=ret)
        with self.assertRaisesMessage(SaleError, 'already approved'):
            services.approve_return(user=self.owner, sale_return=ret)
        with self.assertRaises(SaleError):
            services.reject_return(user=self.owner, sale_return=ret, reason='late')

    def test_reject_needs_a_reason_and_changes_nothing(self):
        sale = self.sell(qty=2, paid='500')
        ret = self.give_back(sale, qty=1, user=self.sales_hb)
        with self.assertRaisesMessage(SaleError, 'reason'):
            services.reject_return(user=self.mgr_hb, sale_return=ret, reason='  ')
        services.reject_return(user=self.mgr_hb, sale_return=ret, reason='Not bought here')
        self.assertEqual(ret.status, SaleReturn.Status.REJECTED)
        self.assertEqual(self.stock(), 98)

    def test_only_at_the_selling_branch_and_not_by_accountants(self):
        sale = self.sell(qty=2, paid='500')
        for user in (self.sales_sb1, self.acc_hb):
            with self.assertRaises(PermissionDenied):
                self.give_back(sale, user=user)


class ReturnDatabaseRuleTests(ReturnTestBase):
    def test_money_must_add_up_and_credit_needs_its_return(self):
        sale = self.sell(qty=2, paid='500')
        ret = self.give_back(sale, qty=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SaleReturn.objects.filter(pk=ret.pk).update(refunded=D('1'))
        with self.assertRaises(IntegrityError), transaction.atomic():
            CustomerPayment.objects.create(branch=self.hb, customer=self.customer, amount=D('5'),
                                           method=RETURN_CREDIT, received_by=self.owner)


class ConcurrentReturnTests(TransactionTestCase):
    """Two people return the last unit of the same invoice at once: only one succeeds."""

    def setUp(self):
        make_shop(self)
        self.sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                         lines=[Line(self.product, 1)], payments=[('cash', D('250'))])

    def test_two_returns_of_the_last_unit(self):
        start, results = threading.Barrier(2), []
        item = self.sale.items.get()

        def give_back(user):
            try:
                start.wait()
                services.create_return(user=user, sale=self.sale, lines=[ReturnLine(item, D('1'))],
                                       settlement=REFUND, refund_method='cash')
                results.append('ok')
            except SaleError:
                results.append('refused')
            finally:
                connection.close()

        threads = [threading.Thread(target=give_back, args=(u,)) for u in (self.owner, self.mgr_hb)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), ['ok', 'refused'])
        self.assertEqual(Stock.objects.get(branch=self.hb, product=self.product).quantity, 100)
