"""Business actions for expenses and cash closing (Stage 8, D-26). Views
call these. Each checks permission again (role AND branch), runs in one
transaction, and never edits a decided expense or a saved closing."""

import datetime
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from audit.services import record as audit
from branches.models import Branch
from common.choices import PaymentMethod
from purchasing.models import SupplierPayment, SupplierPaymentReversal
from sales.models import CustomerPayment, CustomerPaymentReversal, SaleReturn
from .models import CashClosing, Expense, ExpenseReversal

ZERO = Decimal('0.00')
CENT = Decimal('0.01')


class ExpenseError(Exception):
    """An action that cannot be done. The message is shown to the user."""


def money(value, label='Amount'):
    if isinstance(value, float):
        raise ExpenseError(f'{label} must be an exact number, never float.')
    value = Decimal(value)
    if value != value.quantize(CENT):
        raise ExpenseError(f'{label} can have at most 2 decimal places.')
    return value


def _place(branch):
    return str(branch) if branch else 'Head Office'


def _can_work_at(user, branch):
    return user.can_work_at_head_office() if branch is None else user.can_work_at_branch(branch)


def check_can_enter_expense(user, branch):
    if not (user.can_handle_expenses and _can_work_at(user, branch)):
        raise PermissionDenied(f'You are not allowed to enter expenses for {_place(branch)}.')


def check_can_reverse_expense(user, branch):
    if not (user.can_reverse and _can_work_at(user, branch)):
        raise PermissionDenied(f'Only the Owner or a Manager of {_place(branch)} can do this.')


def _require_reason(reason):
    reason = (reason or '').strip()
    if not reason:
        raise ExpenseError('A reason is required.')
    return reason


# --- Expenses -------------------------------------------------------------------

def create_expense(*, user, branch, category, amount, spent_on, method, description='', employee=None):
    """`branch` None = Head Office. Counts at once (owner, 2026-12-08: no
    approval). Salary/bonus needs the employee, of the same branch."""
    check_can_enter_expense(user, branch)
    amount = money(amount)
    if amount <= 0:
        raise ExpenseError('Amount must be more than zero.')
    if spent_on > timezone.localdate():
        raise ExpenseError('An expense cannot be dated in the future.')
    if method not in PaymentMethod.values:
        raise ExpenseError('Choose a valid payment method.')
    if not category.is_active:
        raise ExpenseError(f'{category} is inactive.')
    if branch is not None and not branch.is_active:
        raise ExpenseError(f'{branch} is inactive.')
    if category.needs_employee:
        if employee is None:
            raise ExpenseError(f'Choose the employee for {category}.')
        if not employee.is_active:
            raise ExpenseError(f'{employee} is inactive.')
        if employee.branch_id != (branch.pk if branch else None):
            raise ExpenseError(f'{employee} works at {employee.place}; enter the salary there.')
    elif employee is not None:
        raise ExpenseError(f'{category} is not linked to an employee.')
    with transaction.atomic():
        expense = Expense.objects.create(
            branch=branch, category=category, amount=amount, spent_on=spent_on, method=method,
            description=description.strip(), employee=employee, created_by=user)
        audit(user=user, action='expense.created', obj=expense,
              details={'category': category, 'amount': amount, 'method': method, 'employee': employee})
    return expense


def reverse_expense(*, user, expense, reason):
    """Cancel an expense entered by mistake (CLAUDE.md rule 4)."""
    check_can_reverse_expense(user, expense.branch)
    reason = _require_reason(reason)
    with transaction.atomic():
        locked = Expense.objects.select_for_update().get(pk=expense.pk)
        if ExpenseReversal.objects.filter(expense=locked).exists():
            raise ExpenseError(f'Expense #{locked.pk} was already reversed.')
        ExpenseReversal.objects.create(expense=locked, reason=reason, created_by=user)
        audit(user=user, action='expense.reversed', obj=locked, reason=reason, details={'amount': locked.amount})
    return expense


# --- Employees ------------------------------------------------------------------

def check_can_manage_employee(user, branch):
    if not (user.can_handle_expenses and _can_work_at(user, branch)):
        raise PermissionDenied(f'You are not allowed to manage employees of {_place(branch)}.')


# --- Cash closing ---------------------------------------------------------------

def check_can_close(user, branch):
    if not (user.can_close_cash and user.can_work_at_branch(branch)):
        raise PermissionDenied(f'You are not allowed to close the cash of {branch}.')


def last_closing(branch):
    return CashClosing.objects.filter(branch=branch).order_by('-date', '-pk').first()


def _sum(queryset, field):
    return queryset.aggregate(s=Sum(field))['s'] or ZERO


def cash_movements(branch, start, end):
    """Physical cash in and out at `branch` recorded in (start, end].
    A reversal counts when it is made (cash comes back)."""
    window = dict(created_at__gt=start, created_at__lte=end)
    received = (_sum(CustomerPayment.objects.filter(branch=branch, method=PaymentMethod.CASH, **window), 'amount')
                - _sum(CustomerPaymentReversal.objects.filter(
                    payment__branch=branch, payment__method=PaymentMethod.CASH, **window), 'payment__amount'))
    refunds = _sum(SaleReturn.objects.filter(
        branch=branch, status=SaleReturn.Status.APPROVED, refund_method=PaymentMethod.CASH,
        decided_at__gt=start, decided_at__lte=end), 'refunded')
    cash_exp = Expense.objects.filter(branch=branch, method=PaymentMethod.CASH)
    expenses = (_sum(cash_exp.filter(**window), 'amount')
                - _sum(cash_exp.filter(reversal__created_at__gt=start, reversal__created_at__lte=end), 'amount'))
    supplier = (_sum(SupplierPayment.objects.filter(branch=branch, method=PaymentMethod.CASH, **window), 'amount')
                - _sum(SupplierPaymentReversal.objects.filter(
                    payment__branch=branch, payment__method=PaymentMethod.CASH, **window), 'payment__amount'))
    return {'cash_received': received, 'cash_refunds': refunds, 'cash_expenses': expenses,
            'cash_supplier_payments': supplier}


def _period_start(branch, date, previous):
    if previous is not None:
        return previous.closed_at
    tz = timezone.get_current_timezone()
    return timezone.make_aware(datetime.datetime.combine(date, datetime.time.min), tz)


def cash_preview(branch, date, opening_cash=None):
    """What a closing saved now would show (before the cash is counted)."""
    previous = last_closing(branch)
    opening = previous.counted_cash if previous else (opening_cash or ZERO)
    figures = cash_movements(branch, _period_start(branch, date, previous), timezone.now())
    expected = (opening + figures['cash_received'] - figures['cash_refunds'] - figures['cash_expenses']
                - figures['cash_supplier_payments'])
    return {'previous': previous, 'opening_cash': opening, 'expected_cash': expected, **figures}


def close_cash(*, user, branch, date, counted_cash, opening_cash=None, note=''):
    """Close one day: the expected cash, the counted cash and the
    difference are saved once. Opening cash = the previous closing's
    counted cash; only the very first closing takes it by hand."""
    check_can_close(user, branch)
    counted_cash = money(counted_cash, 'Counted cash')
    if counted_cash < 0:
        raise ExpenseError('Counted cash cannot be negative.')
    if date > timezone.localdate():
        raise ExpenseError('You cannot close a day in the future.')
    with transaction.atomic():
        Branch.objects.select_for_update().get(pk=branch.pk)   # one closing at a time per branch
        previous = last_closing(branch)
        if previous is not None and date <= previous.date:
            raise ExpenseError(f'{branch} is already closed up to {previous.date:%d %b %Y}. '
                               'Choose a later day.')
        if previous is None:
            if opening_cash is None:
                raise ExpenseError('This is the first closing of this branch: enter the opening cash.')
            opening = money(opening_cash, 'Opening cash')
            if opening < 0:
                raise ExpenseError('Opening cash cannot be negative.')
        else:
            opening = previous.counted_cash
        start, end = _period_start(branch, date, previous), timezone.now()
        figures = cash_movements(branch, start, end)
        expected = (opening + figures['cash_received'] - figures['cash_refunds'] - figures['cash_expenses']
                    - figures['cash_supplier_payments'])
        closing = CashClosing.objects.create(
            branch=branch, date=date, opening_cash=opening, expected_cash=expected, counted_cash=counted_cash,
            difference=counted_cash - expected, note=note.strip(), period_start=start, closed_at=end, closed_by=user,
            **figures)
        audit(user=user, action='cash.closed', obj=closing, reason=note.strip(),
              details={'expected': expected, 'counted': counted_cash, 'difference': closing.difference})
    return closing
