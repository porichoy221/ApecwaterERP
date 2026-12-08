"""Expenses and daily cash closing (Stage 8, D-26).

- An `Expense` belongs to a branch, or to the Head Office (branch empty).
  It counts at once, whoever enters it (owner, 2026-12-08: no approval).
  A mistake is corrected by a reversal with a reason (Owner/Manager).
- A salary or bonus is an expense linked to an `Employee` (owner,
  2026-12-08: each salary has an employee record).
- A `CashClosing` records one branch-day: the cash the system expects in
  the drawer and the cash counted. The difference is stored, not hidden.
  Saved once, never changed.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from common.choices import PaymentMethod

MONEY = dict(max_digits=12, decimal_places=2)


class ExpenseCategory(models.Model):
    """Rent, Salary/bonus, Utilities, ... (shared; managed in the admin)."""

    name = models.CharField(max_length=60, unique=True)
    needs_employee = models.BooleanField(default=False, help_text="Tick for salary/bonus: choose the employee.")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'expense categories'

    def __str__(self):
        return self.name


class PlaceQuerySet(models.QuerySet):
    def visible_to(self, user):
        """Rows of the user's branches; Head Office rows (no branch) only for
        the Owner and head-branch expense staff."""
        if user.can_see_all_branches:
            return self
        branch_filter = Q(branch_id__in=user.visible_branch_ids())
        if user.can_work_at_head_office():
            branch_filter |= Q(branch__isnull=True)
        return self.filter(branch_filter)


class ExpenseQuerySet(PlaceQuerySet):
    def update(self, **kwargs):
        raise ValidationError('Expenses cannot be changed. Reverse them with a reason.')

    def delete(self):
        raise ValidationError('Expenses cannot be deleted. Reverse them with a reason.')


class Employee(models.Model):
    """A person on the payroll. Belongs to a branch, or to the Head Office
    (branch empty). Deactivate instead of deleting."""

    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=20, blank=True)
    designation = models.CharField(max_length=60, blank=True)
    branch = models.ForeignKey('branches.Branch', null=True, blank=True, on_delete=models.PROTECT,
                               related_name='employees', help_text="Empty = Head Office.")
    monthly_salary = models.DecimalField(**MONEY, default=0)
    joined_on = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = PlaceQuerySet.as_manager()

    class Meta:
        ordering = ['name']
        constraints = [models.CheckConstraint(condition=Q(monthly_salary__gte=0), name='employee_salary_not_negative')]

    def __str__(self):
        return self.name

    @property
    def place(self):
        return str(self.branch) if self.branch_id else 'Head Office'

    def delete(self, *args, **kwargs):
        raise ValidationError('Employees cannot be deleted. Mark them inactive.')


class Expense(models.Model):
    branch = models.ForeignKey('branches.Branch', null=True, blank=True, on_delete=models.PROTECT,
                               related_name='expenses', help_text="Empty = Head Office.")
    category = models.ForeignKey(ExpenseCategory, on_delete=models.PROTECT, related_name='expenses')
    amount = models.DecimalField(**MONEY)
    spent_on = models.DateField()
    method = models.CharField(max_length=10, choices=PaymentMethod.choices)
    description = models.TextField(blank=True)
    employee = models.ForeignKey(Employee, null=True, blank=True, on_delete=models.PROTECT, related_name='salaries',
                                 help_text="Required for salary/bonus.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='expenses')
    created_at = models.DateTimeField(auto_now_add=True)

    objects = ExpenseQuerySet.as_manager()

    class Meta:
        ordering = ['-spent_on', '-pk']
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name='expense_amount_positive'),
        ]

    def __str__(self):
        return f'Expense #{self.pk}: {self.amount} {self.category}'

    @property
    def place(self):
        return str(self.branch) if self.branch_id else 'Head Office'

    @property
    def is_reversed(self):
        return hasattr(self, 'reversal')

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('Expenses cannot be changed. Reverse them with a reason.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Expenses cannot be deleted. Reverse them with a reason.')


class ExpenseReversal(models.Model):
    """Cancels an expense entered by mistake (Owner/Manager, reason)."""

    expense = models.OneToOneField(Expense, on_delete=models.PROTECT, related_name='reversal')
    reason = models.TextField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name='expense_reversals')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=~Q(reason=''), name='expense_reversal_needs_reason')]


class CashClosingQuerySet(models.QuerySet):
    def visible_to(self, user):
        if user.can_see_all_branches:
            return self
        return self.filter(branch_id__in=user.visible_branch_ids())

    def update(self, **kwargs):
        raise ValidationError('A closed day cannot be changed.')

    def delete(self):
        raise ValidationError('A closed day cannot be deleted.')


class CashClosing(models.Model):
    """One closed day of one branch's cash drawer (physical cash only).

    It counts everything recorded at the branch since the previous closing
    was saved (`period_start` to `closed_at`), so a late entry is never lost:
    it falls into the next closing.

    expected = opening + cash_received - cash_refunds - cash_expenses
               - cash_supplier_payments (CHECK)
    difference = counted - expected (CHECK; negative = cash short)
    """

    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, related_name='cash_closings')
    date = models.DateField()
    opening_cash = models.DecimalField(**MONEY, help_text="Counted cash of the previous closing.")
    cash_received = models.DecimalField(**MONEY, help_text="Cash from customers (sales and dues), net of "
                                                               "payments reversed in the period.")
    cash_refunds = models.DecimalField(**MONEY, help_text="Cash given back for returns.")
    cash_expenses = models.DecimalField(**MONEY, help_text="Net of expenses reversed in the period.")
    cash_supplier_payments = models.DecimalField(**MONEY, help_text="Net of payments reversed in the period.")
    expected_cash = models.DecimalField(**MONEY)
    counted_cash = models.DecimalField(**MONEY)
    difference = models.DecimalField(**MONEY)
    note = models.TextField(blank=True)
    period_start = models.DateTimeField(help_text="Previous closing's time (or the start of the first day).")
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='cash_closings')
    closed_at = models.DateTimeField(default=timezone.now, help_text="End of the period counted.")

    objects = CashClosingQuerySet.as_manager()

    class Meta:
        ordering = ['-date', 'branch']
        constraints = [
            models.UniqueConstraint(fields=['branch', 'date'], name='one_closing_per_branch_day'),
            models.CheckConstraint(
                condition=Q(opening_cash__gte=0, cash_refunds__gte=0, counted_cash__gte=0),
                name='closing_amounts_not_negative'),
            models.CheckConstraint(
                condition=Q(expected_cash=F('opening_cash') + F('cash_received') - F('cash_refunds')
                            - F('cash_expenses') - F('cash_supplier_payments')),
                name='closing_expected_adds_up'),
            models.CheckConstraint(condition=Q(difference=F('counted_cash') - F('expected_cash')),
                                   name='closing_difference_adds_up'),
        ]

    def __str__(self):
        return f'{self.branch} {self.date}'

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('A closed day cannot be changed.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('A closed day cannot be deleted.')
