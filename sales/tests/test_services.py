"""Sales and customer ledger rules, through the service functions."""

import threading
from datetime import date
from decimal import Decimal as D

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase

from customers.models import Customer
from inventory import services as inventory_services
from inventory.models import Stock, StockMovement
from purchasing import services as purchasing_services
from purchasing.models import Supplier
from sales import services
from sales.models import CustomerLedgerEntry, CustomerPayment, Sale
from sales.services import AMOUNT, PERCENT, Discount, Line
from .helpers import make_shop


def stock(branch, product):
    return Stock.objects.get(branch=branch, product=product).quantity


class SaleTestCase(TestCase):
    def setUp(self):
        make_shop(self)

    def sell(self, lines=None, user=None, branch=None, customer='default', **kwargs):
        return services.create_sale(
            user=user or self.sales_hb, branch=branch or self.hb,
            customer=self.customer if customer == 'default' else customer,
            lines=lines if lines is not None else [Line(self.product, 2)], **kwargs)

    def balance(self, branch=None):
        return services.customer_balance(self.customer, branch or self.hb)


class SaleTotalsTests(SaleTestCase):
    def test_simple_sale_uses_selling_price_and_reduces_stock(self):
        sale = self.sell()
        self.assertEqual(sale.total, D('500.00'))
        self.assertEqual(stock(self.hb, self.product), 98)
        self.assertEqual(stock(self.sb1, self.product), 100)  # other branch untouched
        self.assertEqual(StockMovement.objects.filter(movement_type='sale').count(), 1)

    def test_line_discount_percent_and_amount(self):
        sale = self.sell([Line(self.product, 2, discount=Discount(PERCENT, D('10'))),   # 500 - 50
                          Line(self.pipe, D('2.5'), discount=Discount(AMOUNT, D('5')))])  # 50 - 5
        self.assertEqual(sale.subtotal, D('550.00'))
        self.assertEqual(sale.line_discount_total, D('55.00'))
        self.assertEqual(sale.total, D('495.00'))

    def test_invoice_discount_on_top_of_line_discounts(self):
        sale = self.sell([Line(self.product, 4, discount=Discount(AMOUNT, D('100')))],   # 1000 - 100
                         invoice_discount=Discount(PERCENT, D('5')))                       # - 45
        self.assertEqual(sale.invoice_discount, D('45.00'))
        self.assertEqual(sale.total, D('855.00'))

    def test_price_can_be_changed_but_not_below_minimum(self):
        self.assertEqual(self.sell([Line(self.product, 1, unit_price=D('200'))]).total, D('200.00'))
        with self.assertRaises(services.SaleError):
            self.sell([Line(self.product, 1, unit_price=D('199.99'))])

    def test_line_discount_cannot_go_below_minimum(self):
        with self.assertRaises(services.SaleError):
            self.sell([Line(self.product, 2, discount=Discount(AMOUNT, D('100.01')))])  # 399.99 < 400

    def test_invoice_discount_cannot_go_below_minimum(self):
        with self.assertRaises(services.SaleError):
            self.sell([Line(self.product, 2)], invoice_discount=Discount(PERCENT, D('25')))  # 375 < 400
        self.assertFalse(Sale.objects.exists())

    def test_free_item_is_exception_to_minimum_and_reduces_stock(self):
        sale = self.sell([Line(self.product, 1), Line(self.pipe, 3, is_free=True)])
        free = sale.items.get(product=self.pipe)
        self.assertTrue(free.is_free)
        self.assertEqual(free.unit_price, D('20.00'))
        self.assertEqual(free.line_discount, D('60.00'))
        self.assertEqual(free.line_total, D('0.00'))
        self.assertEqual(sale.total, D('250.00'))
        self.assertEqual(stock(self.hb, self.pipe), 497)

    def test_any_salesman_can_give_free_item(self):
        self.sell([Line(self.product, 1, is_free=True)], user=self.sales_hb)
        self.assertEqual(self.balance(), D('0.00'))  # total 0: nothing owed, no ledger line

    def test_discount_bigger_than_line_rejected(self):
        with self.assertRaises(services.SaleError):
            self.sell([Line(self.product, 1, discount=Discount(PERCENT, D('101')))])

    def test_not_enough_stock_saves_nothing(self):
        with self.assertRaises(inventory_services.InsufficientStock):
            self.sell([Line(self.pipe, 5), Line(self.product, 101)])
        self.assertFalse(Sale.objects.exists())
        self.assertEqual(stock(self.hb, self.pipe), 500)
        self.assertFalse(CustomerLedgerEntry.objects.exists())

    def test_half_a_piece_and_duplicates_rejected(self):
        with self.assertRaises(inventory_services.StockError):
            self.sell([Line(self.product, D('0.5'))])
        with self.assertRaises(services.SaleError):
            self.sell([Line(self.product, 1), Line(self.product, 1)])

    def test_unit_cost_is_latest_purchase_price(self):
        supplier = Supplier.objects.create(name='S')
        for cost in ('140.00', '155.50'):
            purchasing_services.create_purchase(user=self.owner, branch=self.hb, supplier=supplier,
                                                items=[(self.product, 1, D(cost))], purchase_date=date(2026, 12, 8))
        sale = self.sell()
        self.assertEqual(sale.items.get().unit_cost, D('155.50'))

    def test_unit_cost_falls_back_to_reference_buying_price(self):
        self.assertEqual(self.sell().items.get().unit_cost, D('150.00'))


class InvoiceNumberTests(SaleTestCase):
    def test_numbers_run_per_branch(self):
        self.assertEqual(self.sell().invoice_no, 'HB-000001')
        self.assertEqual(self.sell().invoice_no, 'HB-000002')
        self.assertEqual(self.sell(user=self.sales_sb1, branch=self.sb1).invoice_no, 'SB1-000001')

    def test_failed_sale_does_not_use_up_a_number(self):
        with self.assertRaises(inventory_services.InsufficientStock):
            self.sell([Line(self.product, 1000)])
        self.assertEqual(self.sell().invoice_no, 'HB-000001')


class PaymentAtSaleTests(SaleTestCase):
    def test_unpaid_part_becomes_due_at_this_branch_only(self):
        sale = self.sell(payments=[('cash', D('300'))])
        self.assertEqual(services.amount_due(sale), D('200.00'))
        self.assertEqual(self.balance(), D('200.00'))
        self.assertEqual(self.balance(self.sb1), D('0.00'))

    def test_several_payment_methods_in_one_sale(self):
        sale = self.sell(payments=[('cash', D('200')), ('bkash', D('250')), ('card', D('50'))])
        self.assertEqual(services.amount_due(sale), D('0.00'))
        self.assertEqual(sale.payments.count(), 3)
        self.assertEqual(self.balance(), D('0.00'))

    def test_overpayment_becomes_advance(self):
        self.sell(payments=[('cash', D('800'))])
        self.assertEqual(self.balance(), D('-300.00'))

    def test_walk_in_must_pay_in_full(self):
        with self.assertRaises(services.SaleError):
            self.sell(customer=None, payments=[('cash', D('499'))])
        sale = self.sell(customer=None, payments=[('cash', D('500'))])
        self.assertIsNone(sale.customer)
        self.assertFalse(CustomerLedgerEntry.objects.exists())

    def test_bad_payment_method_rejected(self):
        with self.assertRaises(services.SaleError):
            self.sell(payments=[('cheque', D('10'))])
        self.assertFalse(Sale.objects.exists())


class LedgerTests(SaleTestCase):
    def test_worked_example_from_business_rules(self):
        # BUSINESS_RULES.md section 5: 5,000 due -> +3,000 -> pay 2,000 -> advance 10,000.
        first = self.sell([Line(self.product, 20)])                         # 5,000
        self.assertEqual(self.balance(), D('5000.00'))
        second = self.sell([Line(self.product, 12)])                        # 3,000
        self.assertEqual(self.balance(), D('8000.00'))
        services.receive_payment(user=self.acc_hb, branch=self.hb, customer=self.customer,
                                 amount=D('2000'), method='cash')
        self.assertEqual(self.balance(), D('6000.00'))
        self.assertEqual(services.amount_due(first), D('3000.00'))    # oldest invoice first
        self.assertEqual(services.amount_due(second), D('3000.00'))
        services.receive_payment(user=self.acc_hb, branch=self.hb, customer=self.customer,
                                 amount=D('10000'), method='bank')
        self.assertEqual(self.balance(), D('-4000.00'))                # 4,000 advance
        self.assertEqual(services.amount_due(first), D('0.00'))
        self.assertEqual(services.amount_due(second), D('0.00'))

    def test_advance_is_used_automatically_on_next_sale(self):
        services.receive_payment(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                 amount=D('1000'), method='nagad', note='Advance for filters')
        sale = self.sell()                                              # 500
        self.assertEqual(services.amount_due(sale), D('0.00'))
        self.assertEqual(self.balance(), D('-500.00'))
        sale2 = self.sell([Line(self.product, 4)])                      # 1,000: 500 from advance
        self.assertEqual(services.amount_due(sale2), D('500.00'))
        self.assertEqual(self.balance(), D('500.00'))

    def test_advance_at_one_branch_is_not_used_at_another(self):
        services.receive_payment(user=self.owner, branch=self.hb, customer=self.customer,
                                 amount=D('1000'), method='cash')
        sale = self.sell(user=self.sales_sb1, branch=self.sb1)
        self.assertEqual(services.amount_due(sale), D('500.00'))
        self.assertEqual(self.balance(self.hb), D('-1000.00'))
        self.assertEqual(self.balance(self.sb1), D('500.00'))

    def test_old_due_is_paid_only_at_its_own_branch(self):
        hb_sale = self.sell()                                           # due 500 at HB
        services.receive_payment(user=self.sales_sb1, branch=self.sb1, customer=self.customer,
                                 amount=D('500'), method='cash')
        self.assertEqual(services.amount_due(hb_sale), D('500.00'))     # untouched
        self.assertEqual(self.balance(self.hb), D('500.00'))
        self.assertEqual(self.balance(self.sb1), D('-500.00'))          # advance at SB1

    def test_allocations_never_exceed_payment(self):
        self.sell([Line(self.product, 2)])
        self.sell([Line(self.product, 2)])
        pay = services.receive_payment(user=self.owner, branch=self.hb, customer=self.customer,
                                       amount=D('700'), method='cash')
        self.assertEqual(sum(a.amount for a in pay.allocations.all()), D('700.00'))
        self.assertEqual(services.unallocated(pay), D('0.00'))

    def test_balance_equals_dues_minus_advances(self):
        self.sell(payments=[('cash', D('100'))])
        self.sell([Line(self.pipe, 10)])
        services.receive_payment(user=self.owner, branch=self.hb, customer=self.customer,
                                 amount=D('1000'), method='cash')
        dues = sum(services.amount_due(s) for s in Sale.objects.filter(customer=self.customer))
        advances = sum(services.unallocated(p) for p in CustomerPayment.objects.filter(customer=self.customer))
        self.assertEqual(self.balance(), dues - advances)


class PermissionTests(SaleTestCase):
    def test_who_can_sell(self):
        for user in (self.owner, self.mgr_hb, self.sales_hb):
            self.sell(user=user)
        with self.assertRaises(PermissionDenied):
            self.sell(user=self.acc_hb)
        with self.assertRaises(PermissionDenied):
            self.sell(user=self.sales_sb1)  # not their branch

    def test_accountant_can_receive_payment_at_own_branch_only(self):
        services.receive_payment(user=self.acc_hb, branch=self.hb, customer=self.customer,
                                 amount=D('1'), method='cash')
        with self.assertRaises(PermissionDenied):
            services.receive_payment(user=self.acc_hb, branch=self.sb1, customer=self.customer,
                                     amount=D('1'), method='cash')


class DatabaseRuleTests(SaleTestCase):
    def test_sale_cannot_be_edited_or_deleted(self):
        sale = self.sell()
        sale.note = 'changed'
        with self.assertRaises(ValidationError):
            sale.save()
        with self.assertRaises(ValidationError):
            sale.delete()
        with self.assertRaises(ValidationError):
            Sale.objects.update(note='x')
        with self.assertRaises(ValidationError):
            CustomerLedgerEntry.objects.all().delete()

    def test_total_must_add_up(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Sale.objects.create(branch=self.hb, invoice_no='X-1', salesman=self.owner, subtotal=D('100'),
                                line_discount_total=D('0'), invoice_discount=D('10'), total=D('100'))

    def test_invoice_number_unique(self):
        sale = self.sell()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Sale.objects.create(branch=self.hb, invoice_no=sale.invoice_no, salesman=self.owner,
                                subtotal=D('1'), line_discount_total=D('0'), invoice_discount=D('0'), total=D('1'))

    def test_customer_phone_unique_after_normalising(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Customer.objects.create(name='Other', phone='01711-000 000')


class ConcurrentSaleTests(TransactionTestCase):
    """Two salesmen save a sale at the same moment: different invoice numbers,
    and only one can take the last unit."""

    def setUp(self):
        make_shop(self)
        inventory_services.adjust_stock(user=self.owner, branch=self.hb, product=self.product,
                                        change=-99, reason='leave 1 for the test')

    def test_two_sales_of_last_unit(self):
        start = threading.Barrier(2)
        results = []

        def sell():
            try:
                start.wait()
                sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=None,
                                            lines=[Line(self.product, 1)], payments=[('cash', D('250'))])
                results.append(sale.invoice_no)
            except inventory_services.InsufficientStock:
                results.append('refused')
            finally:
                connection.close()

        threads = [threading.Thread(target=sell) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), ['HB-000001', 'refused'])
        self.assertEqual(Stock.objects.get(branch=self.hb, product=self.product).quantity, 0)

    def test_two_sales_get_different_invoice_numbers(self):
        start = threading.Barrier(2)
        results = []

        def sell(product):
            try:
                start.wait()
                results.append(services.create_sale(
                    user=self.sales_hb, branch=self.hb, customer=None,
                    lines=[Line(product, 1)], payments=[('cash', product.selling_price)]).invoice_no)
            finally:
                connection.close()

        threads = [threading.Thread(target=sell, args=(p,)) for p in (self.product, self.pipe)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), ['HB-000001', 'HB-000002'])


class ItemNetValueTests(TestCase):
    """Stage 7 groundwork: what each line was really paid for."""

    def setUp(self):
        make_shop(self)

    def test_invoice_discount_is_shared_and_values_add_up_to_the_total(self):
        sale = services.create_sale(
            user=self.sales_hb, branch=self.hb, customer=self.customer,
            lines=[Line(self.product, 1), Line(self.pipe, 3)],
            invoice_discount=services.Discount(services.PERCENT, D('10')))
        values = services.item_net_values(sale)
        self.assertEqual(sum(values.values()), sale.total)
        items = list(sale.items.order_by('pk'))
        # 250 and 60 before the 10% invoice discount (31.00): 225.00 and 54.00.
        self.assertEqual([values[i.pk] for i in items], [D('225.00'), D('54.00')])

    def test_free_item_is_worth_nothing(self):
        sale = services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                    lines=[Line(self.product, 1), Line(self.pipe, 2, is_free=True)])
        values = services.item_net_values(sale)
        free = sale.items.get(is_free=True)
        self.assertEqual(values[free.pk], D('0.00'))
        self.assertEqual(sum(values.values()), D('250.00'))
