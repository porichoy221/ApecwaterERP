"""Purchasing business rules, tested through the service functions."""

from datetime import date
from decimal import Decimal as D

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from inventory import services as inventory_services
from inventory.models import Stock, StockMovement
from inventory.tests.helpers import make_world
from purchasing import services
from purchasing.models import Purchase, PurchaseItem, Supplier, SupplierLedgerEntry, SupplierPayment

TODAY = date(2026, 12, 8)


def stock(branch, product):
    row = Stock.objects.filter(branch=branch, product=product).first()
    return row.quantity if row else D('0')


class PurchasingTestCase(TestCase):
    def setUp(self):
        make_world(self)
        self.supplier = Supplier.objects.create(name='Aqua Parts Ltd')

    def buy(self, user=None, branch=None, items=None, **kwargs):
        return services.create_purchase(
            user=user or self.owner, branch=branch or self.hb, supplier=self.supplier,
            items=[(self.product, 10, D('150.00'))] if items is None else items, purchase_date=TODAY, **kwargs)

    def balance(self):
        return services.supplier_balance(self.supplier)


class CreatePurchaseTests(PurchasingTestCase):
    def test_purchase_raises_stock_and_balance(self):
        p = self.buy(items=[(self.product, 10, D('150.00')), (self.pipe, D('25.5'), D('12.00'))])
        self.assertEqual(p.total, D('1806.00'))  # 1500 + 306
        self.assertEqual(stock(self.hb, self.product), D('10'))
        self.assertEqual(stock(self.hb, self.pipe), D('25.5'))
        self.assertEqual(self.balance(), D('1806.00'))
        self.assertEqual(StockMovement.objects.filter(movement_type='purchase').count(), 2)

    def test_purchase_only_raises_its_own_branch(self):
        self.buy(branch=self.sb1)
        self.assertEqual(stock(self.hb, self.product), 0)
        self.assertEqual(stock(self.sb1, self.product), 10)

    def test_line_total_is_exact_decimal(self):
        p = self.buy(items=[(self.pipe, D('3.33'), D('3.33'))])
        self.assertEqual(p.items.get().line_total, D('11.09'))  # 11.0889 rounded half-even

    def test_paid_now_reduces_balance(self):
        self.buy(paid_amount=D('600.00'), payment_method='bkash')
        self.assertEqual(self.balance(), D('900.00'))
        self.assertEqual(SupplierPayment.objects.get().method, 'bkash')

    def test_paid_now_needs_a_method(self):
        with self.assertRaises(services.PurchasingError):
            self.buy(paid_amount=D('100.00'))
        self.assertFalse(Purchase.objects.exists())

    def test_paying_more_than_total_rejected_and_nothing_saved(self):
        with self.assertRaises(services.PurchasingError):
            self.buy(paid_amount=D('1500.01'), payment_method='cash')
        self.assertFalse(Purchase.objects.exists())
        self.assertEqual(stock(self.hb, self.product), 0)

    def test_empty_purchase_rejected(self):
        with self.assertRaises(services.PurchasingError):
            self.buy(items=[])

    def test_same_product_twice_rejected(self):
        with self.assertRaises(services.PurchasingError):
            self.buy(items=[(self.product, 1, D('1')), (self.product, 2, D('1'))])

    def test_half_a_piece_rejected_and_nothing_saved(self):
        with self.assertRaises(inventory_services.StockError):
            self.buy(items=[(self.pipe, 5, D('12')), (self.product, D('1.5'), D('150'))])
        self.assertFalse(Purchase.objects.exists())
        self.assertEqual(stock(self.hb, self.pipe), 0)

    def test_zero_total_rejected(self):
        with self.assertRaises(services.PurchasingError):
            self.buy(items=[(self.product, 1, D('0.00'))])

    def test_float_cost_rejected(self):
        with self.assertRaises(services.PurchasingError):
            self.buy(items=[(self.product, 1, 150.0)])

    def test_inactive_supplier_rejected(self):
        self.supplier.is_active = False
        self.supplier.save()
        with self.assertRaises(services.PurchasingError):
            self.buy()

    def test_roles_and_branches(self):
        self.buy(user=self.acc_hb)       # accountant at own branch: allowed
        self.buy(user=self.mgr_hb, items=[(self.pipe, 1, D('12'))])
        for user, branch in ((self.sales_hb, self.hb), (self.mgr_hb, self.sb1), (self.acc_hb, self.sb1)):
            with self.assertRaises(PermissionDenied):
                self.buy(user=user, branch=branch)
        self.assertEqual(Purchase.objects.count(), 2)


class SupplierPaymentTests(PurchasingTestCase):
    def setUp(self):
        super().setUp()
        self.buy()  # owe 1500 (bought at HB)

    def pay(self, amount, user=None, branch=None, method='cash'):
        return services.pay_supplier(user=user or self.owner, branch=branch or self.hb,
                                     supplier=self.supplier, amount=amount, method=method, paid_on=TODAY)

    def test_partial_payments(self):
        self.pay(D('500.00'))
        self.pay(D('250.50'), method='bank')
        self.assertEqual(self.balance(), D('749.50'))

    def test_balance_is_company_wide_any_branch_may_pay(self):
        self.buy(branch=self.sb1)            # owe 1500 more, bought at SB1
        self.pay(D('2000.00'), user=self.mgr_hb)  # HB pays part of the SB1 bill too
        self.assertEqual(self.balance(), D('1000.00'))

    def test_overpayment_rejected(self):
        with self.assertRaises(services.PurchasingError):
            self.pay(D('1500.01'))
        self.pay(D('1500.00'))
        self.assertEqual(self.balance(), D('0.00'))

    def test_zero_or_bad_method_rejected(self):
        with self.assertRaises(services.PurchasingError):
            self.pay(D('0'))
        with self.assertRaises(services.PurchasingError):
            self.pay(D('10'), method='cheque')

    def test_salesman_cannot_pay(self):
        with self.assertRaises(PermissionDenied):
            self.pay(D('10'), user=self.sales_hb)

    def test_ledger_matches_worked_example(self):
        # owe 1500 -> pay 500 -> buy 1500 more -> pay 2500 -> 0
        self.pay(D('500'))
        self.buy()
        self.pay(D('2500'))
        amounts = list(SupplierLedgerEntry.objects.order_by('pk').values_list('amount', flat=True))
        self.assertEqual(amounts, [D('1500.00'), D('-500.00'), D('1500.00'), D('-2500.00')])
        self.assertEqual(self.balance(), D('0.00'))


class ReversalTests(PurchasingTestCase):
    def test_reverse_purchase_removes_stock_and_debt(self):
        p = self.buy()
        services.reverse_purchase(user=self.mgr_hb, purchase=p, reason='Entered twice')
        self.assertEqual(stock(self.hb, self.product), 0)
        self.assertEqual(self.balance(), D('0.00'))
        self.assertEqual(StockMovement.objects.filter(movement_type='purchase_reversal').count(), 1)
        p.refresh_from_db()
        self.assertTrue(p.is_reversed)

    def test_reverse_needs_reason_and_only_once(self):
        p = self.buy()
        with self.assertRaises(services.PurchasingError):
            services.reverse_purchase(user=self.owner, purchase=p, reason='  ')
        services.reverse_purchase(user=self.owner, purchase=p, reason='Wrong supplier')
        with self.assertRaises(services.PurchasingError):
            services.reverse_purchase(user=self.owner, purchase=p, reason='again')
        self.assertEqual(self.balance(), D('0.00'))

    def test_cannot_reverse_when_goods_already_gone(self):
        p = self.buy()
        inventory_services.adjust_stock(user=self.owner, branch=self.hb, product=self.product,
                                        change=-1, reason='Sold before sales module exists')
        with self.assertRaises(services.PurchasingError):
            services.reverse_purchase(user=self.owner, purchase=p, reason='mistake')
        self.assertEqual(stock(self.hb, self.product), 9)
        self.assertEqual(self.balance(), D('1500.00'))
        self.assertFalse(hasattr(Purchase.objects.get(pk=p.pk), 'reversal'))

    def test_only_owner_or_manager_of_that_branch_can_reverse(self):
        p = self.buy()
        for user in (self.acc_hb, self.sales_hb):
            with self.assertRaises(PermissionDenied):
                services.reverse_purchase(user=user, purchase=p, reason='x')
        sb1_purchase = self.buy(branch=self.sb1)
        with self.assertRaises(PermissionDenied):
            services.reverse_purchase(user=self.mgr_hb, purchase=sb1_purchase, reason='x')

    def test_reversing_a_paid_purchase_leaves_supplier_owing_us(self):
        p = self.buy(paid_amount=D('1500.00'), payment_method='cash')
        services.reverse_purchase(user=self.owner, purchase=p, reason='Returned whole order')
        self.assertEqual(self.balance(), D('-1500.00'))

    def test_reverse_payment_restores_debt(self):
        self.buy()
        pay = services.pay_supplier(user=self.owner, branch=self.hb, supplier=self.supplier,
                                    amount=D('400'), method='nagad', paid_on=TODAY)
        services.reverse_supplier_payment(user=self.mgr_hb, payment=pay, reason='Typed wrong supplier')
        self.assertEqual(self.balance(), D('1500.00'))
        with self.assertRaises(services.PurchasingError):
            services.reverse_supplier_payment(user=self.owner, payment=pay, reason='again')


class DatabaseRuleTests(PurchasingTestCase):
    def test_financial_records_cannot_be_edited_or_deleted(self):
        p = self.buy()
        p.note = 'changed'
        with self.assertRaises(ValidationError):
            p.save()
        with self.assertRaises(ValidationError):
            p.delete()
        with self.assertRaises(ValidationError):
            SupplierLedgerEntry.objects.all().delete()
        with self.assertRaises(ValidationError):
            Purchase.objects.update(note='x')

    def test_ledger_sign_must_match_type(self):
        p = self.buy()
        with self.assertRaises(IntegrityError), transaction.atomic():
            SupplierLedgerEntry.objects.create(supplier=self.supplier, branch=self.hb, entry_type='purchase',
                                               amount=D('-5'), purchase=p, created_by=self.owner)

    def test_ledger_line_must_point_to_its_record(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            SupplierLedgerEntry.objects.create(supplier=self.supplier, branch=self.hb, entry_type='purchase',
                                               amount=D('5'), created_by=self.owner)

    def test_purchase_item_quantity_must_be_positive(self):
        p = self.buy()
        with self.assertRaises(IntegrityError), transaction.atomic():
            PurchaseItem.objects.create(purchase=p, product=self.pipe, quantity=D('0'),
                                        unit_cost=D('1'), line_total=D('0'))
