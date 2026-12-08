"""Purchasing tables: who we buy from (Supplier), what we bought (Purchase,
PurchaseItem), what we paid (SupplierPayment) and what we owe
(SupplierLedgerEntry).

How much we owe a supplier is never stored as one number. It is the sum of
the supplier's ledger lines (same idea as the customer ledger, DECISIONS.md
D-07): a purchase adds, a payment subtracts, a reversal undoes.

The balance is COMPANY-WIDE (owner decision, DECISIONS.md D-19): one amount
per supplier, which any branch may pay. Each line still records the branch
where the purchase or payment happened, for stock and cash reports.

Purchases, payments and ledger lines are financial records: never edited or
deleted (CLAUDE.md rule 4). A mistake is undone by a reversal with a reason.
All changes go through `purchasing.services`.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


class PaymentMethod(models.TextChoices):
    """Ways money is paid (REQUIREMENTS.md PA-01). Customer payments in
    Stage 5 use the same list."""

    CASH = 'cash', 'Cash'
    BKASH = 'bkash', 'bKash'
    NAGAD = 'nagad', 'Nagad'
    ROCKET = 'rocket', 'Rocket'
    BANK = 'bank', 'Bank'
    CARD = 'card', 'Card'


class BranchScopedQuerySet(models.QuerySet):
    def visible_to(self, user):
        """Rows of the branches this user may see (same rule as
        `Branch.objects.visible_to`)."""
        if user.can_see_all_branches:
            return self
        return self.filter(branch_id__in=user.visible_branch_ids())


class AppendOnlyQuerySet(BranchScopedQuerySet):
    def update(self, **kwargs):
        raise ValidationError('Financial records cannot be changed. Use a reversal.')

    def delete(self):
        raise ValidationError('Financial records cannot be deleted. Use a reversal.')


class AppendOnlyModel(models.Model):
    """Base for financial records: once saved, never changed or deleted."""

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('Financial records cannot be changed. Use a reversal.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Financial records cannot be deleted. Use a reversal.')


class Supplier(models.Model):
    """A company or person we buy from. Shared by all branches (no branch
    field); what the company owes is the sum of `SupplierLedgerEntry`."""

    name = models.CharField(max_length=150, unique=True)
    phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, help_text="Untick instead of deleting.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Purchase(AppendOnlyModel):
    """One supplier bill received at one branch. Saving it raises the
    branch's stock (through `inventory.services.change_stock`)."""

    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, related_name='purchases')
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name='purchases')
    bill_no = models.CharField('supplier bill no.', max_length=50, blank=True)
    purchase_date = models.DateField()
    total = models.DecimalField(max_digits=12, decimal_places=2)
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name='purchases_entered')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-purchase_date', '-pk']
        constraints = [
            models.CheckConstraint(condition=Q(total__gt=0), name='purchase_total_positive'),
        ]

    def __str__(self):
        return f'Purchase #{self.pk} from {self.supplier}'

    @property
    def is_reversed(self):
        return hasattr(self, 'reversal')


class PurchaseItem(AppendOnlyModel):
    """One line of a purchase. Keeps its own unit cost, so profit can later
    be worked out with whichever cost method the client chooses."""

    purchase = models.ForeignKey(Purchase, on_delete=models.PROTECT, related_name='items')
    product = models.ForeignKey('inventory.Product', on_delete=models.PROTECT, related_name='purchase_items')
    quantity = models.DecimalField(max_digits=12, decimal_places=2)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    line_total = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ['pk']
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name='purchase_item_quantity_positive'),
            models.CheckConstraint(condition=Q(unit_cost__gte=0), name='purchase_item_cost_not_negative'),
            models.UniqueConstraint(fields=['purchase', 'product'], name='one_line_per_product_per_purchase'),
        ]

    # PurchaseItem has no branch of its own; filter through the purchase.
    objects = models.Manager()

    def __str__(self):
        return f'{self.quantity} x {self.product.code} @ {self.unit_cost}'


class PurchaseReversal(AppendOnlyModel):
    """Cancels a purchase: stock goes back out and the amount owed is
    removed. A purchase can be reversed only once (one-to-one)."""

    purchase = models.OneToOneField(Purchase, on_delete=models.PROTECT, related_name='reversal')
    reason = models.TextField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name='purchase_reversals')
    created_at = models.DateTimeField(auto_now_add=True)

    objects = models.Manager()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=~Q(reason=''), name='purchase_reversal_needs_reason'),
        ]


class SupplierPayment(AppendOnlyModel):
    """Money paid to a supplier by a branch. May be partial."""

    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, related_name='supplier_payments')
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name='payments')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    method = models.CharField(max_length=10, choices=PaymentMethod.choices)
    paid_on = models.DateField()
    purchase = models.ForeignKey(
        Purchase, null=True, blank=True, on_delete=models.PROTECT, related_name='payments',
        help_text="Set when the payment was made while entering that purchase.")
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name='supplier_payments_entered')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-paid_on', '-pk']
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name='supplier_payment_amount_positive'),
        ]

    def __str__(self):
        return f'Payment #{self.pk} to {self.supplier}: {self.amount}'

    @property
    def is_reversed(self):
        return hasattr(self, 'reversal')


class SupplierPaymentReversal(AppendOnlyModel):
    """Cancels a payment entered by mistake: the amount is owed again."""

    payment = models.OneToOneField(SupplierPayment, on_delete=models.PROTECT, related_name='reversal')
    reason = models.TextField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name='supplier_payment_reversals')
    created_at = models.DateTimeField(auto_now_add=True)

    objects = models.Manager()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=~Q(reason=''), name='payment_reversal_needs_reason'),
        ]


class SupplierLedgerEntry(AppendOnlyModel):
    """One line in "what the company owes this supplier".

    amount > 0: we owe more (purchase, payment reversal).
    amount < 0: we owe less (payment, purchase reversal).
    Balance for a supplier = sum of amounts over all branches. Positive = we
    owe; negative = the supplier owes us (e.g. a paid purchase was reversed).
    `branch` says where it happened; it does not split the balance.
    """

    class Type(models.TextChoices):
        PURCHASE = 'purchase', 'Purchase'
        PAYMENT = 'payment', 'Payment'
        PURCHASE_REVERSAL = 'purchase_reversal', 'Purchase reversal'
        PAYMENT_REVERSAL = 'payment_reversal', 'Payment reversal'

    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name='ledger_entries')
    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, related_name='supplier_ledger_entries')
    entry_type = models.CharField(max_length=20, choices=Type.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    purchase = models.ForeignKey(Purchase, null=True, blank=True, on_delete=models.PROTECT,
                                 related_name='ledger_entries')
    payment = models.ForeignKey(SupplierPayment, null=True, blank=True, on_delete=models.PROTECT,
                                related_name='ledger_entries')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name='supplier_ledger_entries')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        verbose_name_plural = 'supplier ledger entries'
        indexes = [models.Index(fields=['supplier', 'created_at'], name='supplier_ledger_supplier')]
        constraints = [
            models.CheckConstraint(condition=~Q(amount=0), name='supplier_ledger_amount_not_zero'),
            # Each line points to exactly the record that caused it.
            models.CheckConstraint(
                condition=(Q(entry_type__in=['purchase', 'purchase_reversal'],
                             purchase__isnull=False, payment__isnull=True)
                           | Q(entry_type__in=['payment', 'payment_reversal'],
                               payment__isnull=False, purchase__isnull=True)),
                name='supplier_ledger_points_to_its_record',
            ),
            # Purchases and payment reversals add; payments and purchase reversals subtract.
            models.CheckConstraint(
                condition=(Q(entry_type__in=['purchase', 'payment_reversal'], amount__gt=0)
                           | Q(entry_type__in=['payment', 'purchase_reversal'], amount__lt=0)),
                name='supplier_ledger_sign_matches_type',
            ),
        ]

    def __str__(self):
        return f'{self.get_entry_type_display()} {self.amount} ({self.supplier} @ {self.branch})'
