"""Stage 8: expenses and daily cash closing (D-26)."""

import datetime
from decimal import Decimal as D

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from expenses import services
from accounts.models import User
from expenses.models import CashClosing, Employee, Expense, ExpenseCategory
from expenses.services import ExpenseError
from purchasing import services as purchasing_services
from purchasing.models import Supplier
from sales import services as sales_services
from sales.services import Line, ReturnLine
from sales.tests.helpers import make_shop

TODAY = timezone.localdate


class Base(TestCase):
    def setUp(self):
        make_shop(self)
        self.rent = ExpenseCategory.objects.get(name='Rent')
        self.salary = ExpenseCategory.objects.get(name='Salary/bonus')

    def spend(self, user=None, branch='hb', amount='1000', method='cash', **kwargs):
        branch = self.hb if branch == 'hb' else branch
        return services.create_expense(user=user or self.owner, branch=branch, category=kwargs.pop('category', self.rent),
                                       amount=D(amount), spent_on=kwargs.pop('spent_on', TODAY()), method=method,
                                       **kwargs)


class ExpenseTests(Base):
    def test_default_categories_exist_and_salary_needs_an_employee(self):
        self.assertEqual(ExpenseCategory.objects.count(), 8)
        self.assertTrue(self.salary.needs_employee)
        self.assertFalse(self.rent.needs_employee)

    def test_every_expense_role_enters_and_it_counts_at_once(self):
        for user in (self.owner, self.mgr_hb, self.acc_hb):
            self.assertEqual(self.spend(user).created_by, user)

    def test_salary_needs_an_active_employee_of_the_same_branch(self):
        rafiq = Employee.objects.create(name='Rafiq', branch=self.hb, monthly_salary=D('15000'))
        with self.assertRaisesMessage(ExpenseError, 'Choose the employee'):
            self.spend(category=self.salary)
        e = self.spend(category=self.salary, employee=rafiq, amount='15000')
        self.assertEqual(list(rafiq.salaries.all()), [e])
        with self.assertRaisesMessage(ExpenseError, 'enter the salary there'):
            self.spend(category=self.salary, employee=rafiq, branch=self.sb1)
        with self.assertRaisesMessage(ExpenseError, 'not linked'):
            self.spend(employee=rafiq)
        rafiq.is_active = False
        rafiq.save()
        with self.assertRaisesMessage(ExpenseError, 'inactive'):
            self.spend(category=self.salary, employee=rafiq)

    def test_reverse_needs_owner_or_manager_and_a_reason_and_happens_once(self):
        e = self.spend(self.acc_hb)
        with self.assertRaises(PermissionDenied):
            services.reverse_expense(user=self.acc_hb, expense=e, reason='x')
        with self.assertRaisesMessage(ExpenseError, 'reason'):
            services.reverse_expense(user=self.mgr_hb, expense=e, reason=' ')
        services.reverse_expense(user=self.mgr_hb, expense=e, reason='Typed twice')
        with self.assertRaisesMessage(ExpenseError, 'already reversed'):
            services.reverse_expense(user=self.mgr_hb, expense=e, reason='again')

    def test_who_may_enter_where(self):
        for user in (self.sales_hb, self.sales_sb1):
            with self.assertRaises(PermissionDenied):
                self.spend(user)
        with self.assertRaises(PermissionDenied):
            self.spend(self.acc_hb, branch=self.sb1)

    def test_head_office_expenses_only_for_owner_and_head_branch_staff(self):
        e = self.spend(self.acc_hb, branch=None)           # acc_hb works at the head branch
        self.assertEqual(e.place, 'Head Office')
        acc_sb1 = User.objects.create_user('acc1', password='x', role=User.Role.ACCOUNTANT, branch=self.sb1)
        with self.assertRaises(PermissionDenied):
            self.spend(acc_sb1, branch=None)
        self.assertNotIn(e, Expense.objects.visible_to(acc_sb1))
        self.assertIn(e, Expense.objects.visible_to(self.acc_hb))
        self.assertIn(e, Expense.objects.visible_to(self.owner))

    def test_amount_date_and_method_checked(self):
        with self.assertRaises(ExpenseError):
            self.spend(amount='0')
        with self.assertRaisesMessage(ExpenseError, 'future'):
            self.spend(spent_on=TODAY() + datetime.timedelta(days=1))
        with self.assertRaises(ExpenseError):
            self.spend(method='cheque')

    def test_expenses_cannot_be_changed_or_deleted(self):
        e = self.spend()
        for action in (e.delete, e.save, Expense.objects.all().delete, lambda: Expense.objects.update(amount=1)):
            with self.assertRaises(ValidationError):
                action()


class CashClosingTests(Base):
    def test_expected_cash_counts_only_cash_of_this_branch_since_the_last_closing(self):
        sales_services.create_sale(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                   lines=[Line(self.product, 4)],
                                   payments=[('cash', D('700')), ('bkash', D('300'))])          # cash in 700
        sale = sales_services.create_sale(user=self.sales_hb, branch=self.hb, customer=None,
                                          lines=[Line(self.product, 1)], payments=[('cash', D('250'))])
        sales_services.create_return(user=self.owner, sale=sale, settlement='refund', refund_method='cash',
                                     lines=[ReturnLine(sale.items.get(), D('1'))])                # refund 250
        mistake = self.spend(amount='100')                                                       # cash expense
        self.spend(amount='999', method='bank')                                                  # not cash
        supplier = Supplier.objects.create(name='Pure Co')
        purchasing_services.create_purchase(user=self.owner, branch=self.hb, supplier=supplier,
                                            items=[(self.product, 1, D('150'))], purchase_date=TODAY(),
                                            paid_amount=D('150'), payment_method='cash')          # supplier 150
        self.spend(amount='75', branch=self.sb1)                                                 # other branch

        first = services.close_cash(user=self.sales_hb, branch=self.hb, date=TODAY(), counted_cash=D('1690'),
                                    opening_cash=D('1500'))
        self.assertEqual((first.cash_received, first.cash_refunds, first.cash_expenses, first.cash_supplier_payments),
                         (D('950'), D('250'), D('100'), D('150')))
        self.assertEqual(first.expected_cash, D('1950'))       # 1500 + 950 - 250 - 100 - 150
        self.assertEqual(first.difference, D('-260'))          # cash short, saved as it is
        with self.assertRaises(ValidationError):
            first.save()

        # Next day: opening = yesterday's counted cash; a late reversal gives the cash back.
        services.reverse_expense(user=self.owner, expense=mistake, reason='Entered twice')
        sales_services.receive_payment(user=self.sales_hb, branch=self.hb, customer=self.customer,
                                       amount=D('40'), method='cash')
        later = services.cash_preview(self.hb, TODAY())
        self.assertEqual((later['opening_cash'], later['cash_received'], later['cash_expenses']),
                         (D('1690'), D('40'), D('-100')))
        self.assertEqual(later['expected_cash'], D('1830'))

    def test_one_closing_per_day_in_order_and_opening_needed_first(self):
        with self.assertRaisesMessage(ExpenseError, 'opening cash'):
            services.close_cash(user=self.mgr_hb, branch=self.hb, date=TODAY(), counted_cash=D('0'))
        services.close_cash(user=self.mgr_hb, branch=self.hb, date=TODAY() - datetime.timedelta(days=1),
                            counted_cash=D('500'), opening_cash=D('500'))
        self.spend(amount='40')
        second = services.close_cash(user=self.acc_hb, branch=self.hb, date=TODAY(), counted_cash=D('460'))
        self.assertEqual((second.opening_cash, second.cash_expenses, second.expected_cash, second.difference),
                         (D('500'), D('40'), D('460'), D('0')))
        with self.assertRaisesMessage(ExpenseError, 'already closed'):
            services.close_cash(user=self.acc_hb, branch=self.hb, date=TODAY(), counted_cash=D('460'))
        with self.assertRaisesMessage(ExpenseError, 'future'):
            services.close_cash(user=self.owner, branch=self.sb1, date=TODAY() + datetime.timedelta(days=1),
                                counted_cash=D('1'), opening_cash=D('0'))

    def test_who_may_close(self):
        for user in (self.owner, self.mgr_hb, self.acc_hb, self.sales_hb):
            self.assertTrue(user.can_close_cash)
        with self.assertRaises(PermissionDenied):
            services.close_cash(user=self.sales_hb, branch=self.sb1, date=TODAY(), counted_cash=D('0'),
                                opening_cash=D('0'))
        with self.assertRaises(IntegrityError), transaction.atomic():
            CashClosing.objects.create(branch=self.hb, date=TODAY(), opening_cash=0, cash_received=0, cash_refunds=0,
                                       cash_expenses=0, cash_supplier_payments=0, expected_cash=5, counted_cash=5,
                                       difference=0, period_start=timezone.now(), closed_by=self.owner)


class PageTests(Base):
    def test_salesman_has_no_expense_pages_but_can_close_the_day(self):
        self.client.force_login(self.sales_hb)
        for name in ('expenses_list', 'expenses_create', 'employees_list', 'employees_create'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)
        for name in ('closing_list', 'closing_create'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_accountant_adds_employee_and_pays_salary(self):
        self.client.force_login(self.acc_hb)
        r = self.client.post(reverse('employees_create'), {'name': 'Rafiq', 'place': str(self.hb.pk),
                                                           'monthly_salary': '15000', 'is_active': 'on'})
        rafiq = Employee.objects.get()
        self.assertRedirects(r, reverse('employees_detail', args=(rafiq.pk,)))
        r = self.client.post(reverse('expenses_create'), {
            'place': str(self.hb.pk), 'category': self.salary.pk, 'employee': rafiq.pk, 'amount': '15000',
            'spent_on': TODAY().isoformat(), 'method': 'cash', 'description': 'November salary'})
        e = Expense.objects.get()
        self.assertRedirects(r, reverse('expenses_detail', args=(e.pk,)))
        self.assertContains(self.client.get(reverse('employees_detail', args=(rafiq.pk,))), 'November salary')
        self.assertEqual(self.client.post(reverse('expenses_reverse', args=(e.pk,)), {'reason': 'x'}).status_code, 403)
        self.client.force_login(self.mgr_hb)
        self.client.post(reverse('expenses_reverse', args=(e.pk,)), {'reason': 'Wrong month'})
        self.assertTrue(Expense.objects.get().is_reversed)

    def test_employee_of_another_branch_is_hidden(self):
        other = Employee.objects.create(name='Sumi', branch=self.sb1)
        self.client.force_login(self.acc_hb)
        self.assertEqual(self.client.get(reverse('employees_detail', args=(other.pk,))).status_code, 404)

    def test_close_the_day_page(self):
        self.client.force_login(self.sales_hb)
        r = self.client.get(reverse('closing_create'))
        self.assertIn('preview', r.context)
        r = self.client.post(reverse('closing_create'), {'branch': self.hb.pk, 'date': TODAY().isoformat(),
                                                         'counted_cash': '90', 'opening_cash': '100', 'note': ''})
        c = CashClosing.objects.get()
        self.assertRedirects(r, reverse('closing_detail', args=(c.pk,)))
        self.assertEqual(c.difference, D('-10'))
        self.client.force_login(self.sales_sb1)
        self.assertEqual(self.client.get(reverse('closing_detail', args=(c.pk,))).status_code, 404)
