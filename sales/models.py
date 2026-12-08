"""Sales, customer payments and the customer ledger (Stage 5).

Money rules (BUSINESS_RULES.md sections 4 and 5):
- What a customer owes at a branch = sum of their `CustomerLedgerEntry`
  lines at that branch. A sale adds (+), a payment subtracts (-).
  Positive = due; negative = advance. Each branch has its own balance (D-12).
- Which invoices a payment paid is recorded in `PaymentAllocation`
  (oldest invoice first). A payment's unallocated part is the advance, and
  is used automatically on the next sale at that branch.
- Sales, payments, allocations and ledger lines are never edited or deleted.
- Returns and exchanges (Stage 7, D-25): a `SaleReturn` is decided once
  (pending -> approved or rejected). On approval its value first lowers the
  due on the original invoice (a `return` ledger line); the rest is either
  refunded or becomes a "return credit" payment that pays other dues at
  that branch and then stays as an advance.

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

    @property
    def reversal(self):
        """The approved return that reversed this whole sale, if any."""
        return self.returns.filter(is_reversal=True, status='approved').first()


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


# Customer payments may also be a "return credit" (Stage 7): not money
# received, but the value of returned goods kept on the customer's account.
RETURN_CREDIT = 'return_credit'
CUSTOMER_PAYMENT_METHODS = PaymentMethod.choices + [(RETURN_CREDIT, 'Return credit')]


class CustomerPayment(AppendOnlyModel):
    """Money received from a customer at a branch: with a sale, against old
    dues, or in advance. What it paid for is in `PaymentAllocation`."""

    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, related_name='customer_payments')
    customer = models.ForeignKey('customers.Customer', null=True, blank=True, on_delete=models.PROTECT,
                                 related_name='payments')
    sale = models.ForeignKey(Sale, null=True, blank=True, on_delete=models.PROTECT, related_name='payments',
                             help_text="Set when received together with that sale.")
    amount = models.DecimalField(**MONEY)
    method = models.CharField(max_length=15, choices=CUSTOMER_PAYMENT_METHODS)
    note = models.TextField(blank=True)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                    related_name='customer_payments_received')
    sale_return = models.ForeignKey('SaleReturn', null=True, blank=True, on_delete=models.PROTECT,
                                    related_name='credit_payments',
                                    help_text="Set for a return credit (method 'Return credit').")
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        ordering = ['created_at', 'pk']
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name='customer_payment_amount_positive'),
            # A payment without a customer is only possible as part of a walk-in sale.
            models.CheckConstraint(condition=Q(customer__isnull=False) | Q(sale__isnull=False),
                                   name='payment_has_customer_or_sale'),
            # A return credit always points to its return, and only it does.
            models.CheckConstraint(
                condition=(Q(method=RETURN_CREDIT, sale_return__isnull=False, customer__isnull=False)
                           | (~Q(method=RETURN_CREDIT) & Q(sale_return__isnull=True))),
                name='return_credit_links_its_return'),
        ]

    def __str__(self):
        return f'{self.amount} by {self.get_method_display()}'

    @property
    def is_reversed(self):
        return hasattr(self, 'reversal')


class CustomerPaymentReversal(AppendOnlyModel):
    """Cancels a customer payment entered by mistake (Stage 10): the money
    is owed again. The payment's allocations stop counting (the invoices it
    paid are due again) and a +amount ledger line is added. Owner/Manager,
    with a reason; once per payment."""

    payment = models.OneToOneField(CustomerPayment, on_delete=models.PROTECT, related_name='reversal')
    reason = models.TextField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name='customer_payment_reversals')
    created_at = models.DateTimeField(auto_now_add=True)

    objects = models.Manager()

    class Meta:
        constraints = [models.CheckConstraint(condition=~Q(reason=''), name='customer_payment_reversal_reason')]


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
    Sale: +total (owes more). Payment: -amount (owes less / advance).
    Return: -the part of a return that lowered that invoice's due."""

    class Type(models.TextChoices):
        SALE = 'sale', 'Sale'
        PAYMENT = 'payment', 'Payment'
        RETURN = 'return', 'Return'
        PAYMENT_REVERSAL = 'payment_reversal', 'Payment reversed'

    customer = models.ForeignKey('customers.Customer', on_delete=models.PROTECT, related_name='ledger_entries')
    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, related_name='customer_ledger_entries')
    entry_type = models.CharField(max_length=20, choices=Type.choices)
    amount = models.DecimalField(**MONEY)
    sale = models.ForeignKey(Sale, null=True, blank=True, on_delete=models.PROTECT, related_name='ledger_entries')
    payment = models.ForeignKey(CustomerPayment, null=True, blank=True, on_delete=models.PROTECT,
                                related_name='ledger_entries')
    sale_return = models.ForeignKey('SaleReturn', null=True, blank=True, on_delete=models.PROTECT,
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
                condition=(Q(entry_type='sale', amount__gt=0, sale__isnull=False, payment__isnull=True,
                             sale_return__isnull=True)
                           | Q(entry_type='payment', amount__lt=0, payment__isnull=False, sale__isnull=True,
                               sale_return__isnull=True)
                           | Q(entry_type='return', amount__lt=0, sale_return__isnull=False, sale__isnull=True,
                               payment__isnull=True)
                           | Q(entry_type='payment_reversal', amount__gt=0, payment__isnull=False, sale__isnull=True,
                               sale_return__isnull=True)),
                name='customer_ledger_sign_and_link_v3',
            ),
        ]


class SaleReturnQuerySet(BranchScopedQuerySet):
    pass


class SaleReturn(models.Model):
    """Goods brought back from one sale (Stage 7, D-25). An exchange is a
    return kept as credit followed by a normal new sale, which uses the
    credit automatically.

    Decided once: pending -> approved or rejected. Owner and Manager returns
    are approved at once; a salesman's return waits for an Owner or Manager
    of that branch (owner, 2026-12-08). Stock and money change only on
    approval. Only at the branch of the sale. The money fields are filled
    on approval:
        credit_total = applied_to_invoice + refunded + credited (CHECK)
    """

    class Status(models.TextChoices):
        PENDING = 'pending', 'Waiting for approval'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'

    class Settlement(models.TextChoices):
        REFUND = 'refund', 'Give the money back'
        CREDIT = 'credit', 'Keep as credit (pays dues, then advance)'

    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, related_name='sale_returns')
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name='returns')
    customer = models.ForeignKey('customers.Customer', null=True, blank=True, on_delete=models.PROTECT,
                                 related_name='sale_returns',
                                 help_text="The sale's customer; for a walk-in sale kept as credit, the "
                                           "customer who gets the credit.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    settlement = models.CharField(max_length=10, choices=Settlement.choices)
    refund_method = models.CharField(max_length=10, choices=PaymentMethod.choices, blank=True)
    note = models.TextField(blank=True)
    is_reversal = models.BooleanField(default=False, help_text="The whole sale reversed by an Owner/Manager "
                                                               "(Stage 10); `note` holds the reason.")
    is_exchange = models.BooleanField(default=False, help_text="The customer takes other items instead: the "
                                                               "value is kept as credit and used on a new sale (D-32).")
    credit_total = models.DecimalField(**MONEY, help_text="Value of the returned goods.")
    applied_to_invoice = models.DecimalField(**MONEY, default=0)
    refunded = models.DecimalField(**MONEY, default=0)
    credited = models.DecimalField(**MONEY, default=0)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                     related_name='sale_returns_requested')
    created_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                   related_name='sale_returns_decided')
    decided_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)

    objects = SaleReturnQuerySet.as_manager()

    class Meta:
        ordering = ['-created_at', '-pk']
        constraints = [
            models.CheckConstraint(
                condition=Q(credit_total__gte=0, applied_to_invoice__gte=0, refunded__gte=0, credited__gte=0),
                name='return_money_not_negative'),
            models.CheckConstraint(
                condition=(Q(status='pending', decided_by__isnull=True, decided_at__isnull=True)
                           | (~Q(status='pending') & Q(decided_by__isnull=False, decided_at__isnull=False))),
                name='return_decision_matches_status'),
            models.CheckConstraint(condition=~Q(status='rejected') | ~Q(rejection_reason=''),
                                   name='return_reject_needs_reason'),
            models.CheckConstraint(condition=~Q(is_reversal=True) | ~Q(note=''), name='sale_reversal_needs_reason'),
            models.CheckConstraint(condition=~Q(is_exchange=True) | Q(settlement='credit', is_reversal=False),
                                   name='return_exchange_is_credit'),
            models.CheckConstraint(
                condition=~Q(status='approved')
                | Q(credit_total=F('applied_to_invoice') + F('refunded') + F('credited')),
                name='return_money_adds_up'),
            # Credit needs a customer account; a refund needs a method.
            models.CheckConstraint(
                condition=(Q(settlement='credit', customer__isnull=False, refund_method='')
                           | (Q(settlement='refund') & ~Q(refund_method=''))),
                name='return_settlement_is_complete'),
        ]

    def __str__(self):
        return self.number

    @property
    def number(self):
        return f'{self.branch.code}-R{self.pk:06d}'

    @property
    def is_pending(self):
        return self.status == self.Status.PENDING


class SaleReturnItem(models.Model):
    """One returned invoice line. `credit` is what the customer paid for
    this quantity (D-25): fixed when the return is entered."""

    class Condition(models.TextChoices):
        RESTOCK = 'restock', 'Back to stock'
        DAMAGED = 'damaged', 'Damaged (not sellable)'

    sale_return = models.ForeignKey(SaleReturn, on_delete=models.PROTECT, related_name='items')
    sale_item = models.ForeignKey(SaleItem, on_delete=models.PROTECT, related_name='return_items')
    quantity = models.DecimalField(**MONEY)
    condition = models.CharField(max_length=10, choices=Condition.choices)
    credit = models.DecimalField(**MONEY)

    class Meta:
        ordering = ['pk']
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name='return_item_quantity_positive'),
            models.CheckConstraint(condition=Q(credit__gte=0), name='return_item_credit_not_negative'),
            models.UniqueConstraint(fields=['sale_return', 'sale_item'], name='one_return_line_per_sale_line'),
        ]
