"""Sales, customer payments and the customer ledger (Stage 5).

Money rules (BUSINESS_RULES.md sections 4 and 5):
- What a customer owes at a branch = sum of their `CustomerLedgerEntry`
  lines at that branch. A sale adds (+), a payment subtracts (-).
  Positive = due; negative = advance. Each branch has its own balance (D-12).
- Which invoices a payment paid is recorded in `PaymentAllocation`
  (oldest invoice first). A payment's unallocated part is the advance, and
  is used automatically on the next sale at that branch.
- Sales, payments, allocations and ledger lines are never edited or deleted.

Only `sales.services` creates these rows.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from common.choices import PaymentMethod

MONEY = dict(max_digits=12, decimal_places=2)


class BranchScopedQuerySet(models.QuerySet):
    def visible_to(self, user):
        if user.can_see_all_branches:
            return self
        return self.filter(branch_id__in=user.visible_branch_ids())


class AppendOnlyQuerySet(BranchScopedQuerySet):
    def update(self, **kwargs):
        raise ValidationError('Financial records cannot be changed.')

    def delete(self):
        raise ValidationError('Financial records cannot be deleted.')


class AppendOnlyModel(models.Model):
    """Base for financial records: once saved, never changed or deleted."""

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('Financial records cannot be changed.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Financial records cannot be deleted.')


class InvoiceCounter(models.Model):
    """The last invoice number used at a branch. Locked with
    `select_for_update()` while a sale is saved, so two sales can never get
    the same number (design point C-8). `Sale.invoice_no` is also unique."""

    branch = models.OneToOneField('branches.Branch', on_delete=models.PROTECT, related_name='invoice_counter')
    last_number = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f'{self.branch.code}: {self.last_number}'


class Sale(AppendOnlyModel):
    """One invoice. Totals are worked out by the service and stored, so an
    old invoice never changes when prices change later.

    total = subtotal - line_discount_total - invoice_discount (database CHECK).
    VAT is included in prices (owner, 2026-12-08); no separate VAT line.
    """

    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, related_name='sales')
    invoice_no = models.CharField(max_length=20, unique=True)
    customer = models.ForeignKey('customers.Customer', null=True, blank=True, on_delete=models.PROTECT,
                                 related_name='sales', help_text="Empty for a walk-in sale (paid in full).")
    salesman = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='sales')
    subtotal = models.DecimalField(**MONEY, help_text="Sum of quantity x price, before discounts.")
    line_discount_total = models.DecimalField(**MONEY)
    invoice_discount = models.DecimalField(**MONEY)
    total = models.DecimalField(**MONEY, help_text="What the customer must pay.")
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        ordering = ['-created_at', '-pk']
        indexes = [models.Index(fields=['customer', 'branch', 'created_at'], name='sale_customer_branch_time')]
        constraints = [
            models.CheckConstraint(condition=Q(total__gte=0), name='sale_total_not_negative'),
            models.CheckConstraint(condition=Q(line_discount_total__gte=0, invoice_discount__gte=0),
                                   name='sale_discounts_not_negative'),
            models.CheckConstraint(
                condition=Q(total=F('subtotal') - F('line_discount_total') - F('invoice_discount')),
                name='sale_total_adds_up'),
        ]

    def __str__(self):
        return self.invoice_no


class SaleItem(AppendOnlyModel):
    """One invoice line. Keeps the price, discount and unit cost of the day,
    so later price changes never alter old invoices or old profit."""

    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name='items')
    product = models.ForeignKey('inventory.Product', on_delete=models.PROTECT, related_name='sale_items')
    quantity = models.DecimalField(**MONEY)
    unit_price = models.DecimalField(**MONEY, help_text="Price per unit before discount (VAT included).")
    line_discount = models.DecimalField(**MONEY, default=0)
    line_total = models.DecimalField(**MONEY, help_text="quantity x unit_price - line_discount")
    is_free = models.BooleanField(default=False, help_text="Given free: discount = full line amount (D-20).")
    unit_cost = models.DecimalField(**MONEY, help_text="Latest purchase price when sold (cost method, D-21).")

    objects = models.Manager()

    class Meta:
        ordering = ['pk']
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name='sale_item_quantity_positive'),
            models.CheckConstraint(condition=Q(unit_price__gte=0, unit_cost__gte=0, line_discount__gte=0,
                                               line_total__gte=0), name='sale_item_money_not_negative'),
            models.CheckConstraint(condition=~Q(is_free=True) | Q(line_total=0), name='free_item_total_is_zero'),
            models.UniqueConstraint(fields=['sale', 'product'], name='one_line_per_product_per_sale'),
        ]


class CustomerPayment(AppendOnlyModel):
    """Money received from a customer at a branch: with a sale, against old
    dues, or in advance. What it paid for is in `PaymentAllocation`."""

    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, related_name='customer_payments')
    customer = models.ForeignKey('customers.Customer', null=True, blank=True, on_delete=models.PROTECT,
                                 related_name='payments')
    sale = models.ForeignKey(Sale, null=True, blank=True, on_delete=models.PROTECT, related_name='payments',
                             help_text="Set when received together with that sale.")
    amount = models.DecimalField(**MONEY)
    method = models.CharField(max_length=10, choices=PaymentMethod.choices)
    note = models.TextField(blank=True)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                    related_name='customer_payments_received')
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        ordering = ['created_at', 'pk']
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name='customer_payment_amount_positive'),
            # A payment without a customer is only possible as part of a walk-in sale.
            models.CheckConstraint(condition=Q(customer__isnull=False) | Q(sale__isnull=False),
                                   name='payment_has_customer_or_sale'),
        ]

    def __str__(self):
        return f'{self.amount} by {self.get_method_display()}'


class PaymentAllocation(AppendOnlyModel):
    """This much of a payment went to this invoice. The sum of a payment's
    allocations never exceeds the payment (checked in the service under a
    lock, design point C-9)."""

    payment = models.ForeignKey(CustomerPayment, on_delete=models.PROTECT, related_name='allocations')
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name='allocations')
    amount = models.DecimalField(**MONEY)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = models.Manager()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name='allocation_amount_positive'),
            models.UniqueConstraint(fields=['payment', 'sale'], name='one_allocation_per_payment_sale'),
        ]


class CustomerLedgerEntry(AppendOnlyModel):
    """One line of a customer's account at one branch.
    Sale: +total (owes more). Payment: -amount (owes less / advance)."""

    class Type(models.TextChoices):
        SALE = 'sale', 'Sale'
        PAYMENT = 'payment', 'Payment'

    customer = models.ForeignKey('customers.Customer', on_delete=models.PROTECT, related_name='ledger_entries')
    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, related_name='customer_ledger_entries')
    entry_type = models.CharField(max_length=10, choices=Type.choices)
    amount = models.DecimalField(**MONEY)
    sale = models.ForeignKey(Sale, null=True, blank=True, on_delete=models.PROTECT, related_name='ledger_entries')
    payment = models.ForeignKey(CustomerPayment, null=True, blank=True, on_delete=models.PROTECT,
                                related_name='ledger_entries')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name='customer_ledger_entries')
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        ordering = ['-created_at', '-pk']
        verbose_name_plural = 'customer ledger entries'
        indexes = [models.Index(fields=['customer', 'branch'], name='cust_ledger_customer_branch')]
        constraints = [
            models.CheckConstraint(
                condition=(Q(entry_type='sale', amount__gt=0, sale__isnull=False, payment__isnull=True)
                           | Q(entry_type='payment', amount__lt=0, payment__isnull=False, sale__isnull=True)),
                name='customer_ledger_sign_and_link',
            ),
        ]
