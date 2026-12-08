"""Inventory tables: what we sell (Category, Product) and how many of each we
have at each branch (Stock), with the full history of changes (StockMovement).

Golden rule (CLAUDE.md rule 2): never change `Stock.quantity` directly.
Always call `inventory.services.change_stock()`, which locks the row, refuses
to go below zero and writes a `StockMovement` in the same transaction.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


class Category(models.Model):
    """A group of products, e.g. "RO purifiers", "Filters", "Spare parts".

    Shared by all branches, so it has no branch field.
    """

    name = models.CharField(max_length=100, unique=True)
    is_active = models.BooleanField(default=True, help_text="Untick instead of deleting.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'categories'

    def __str__(self):
        return self.name


class Product(models.Model):
    """Something we buy and sell. Shared by all branches (no branch field):
    each branch's quantity is kept in `Stock`, not here.

    Products are never deleted (old sales will point to them); untick
    `is_active` to hide one.
    """

    class Unit(models.TextChoices):
        PIECE = 'pcs', 'Piece'
        SET = 'set', 'Set'
        BOX = 'box', 'Box'
        PACKET = 'pkt', 'Packet'
        ROLL = 'roll', 'Roll'
        METRE = 'm', 'Metre'
        LITRE = 'l', 'Litre'

    # Units that can be sold in parts (2.5 metres of pipe). Every other unit
    # is counted in whole numbers; `services.change_stock()` checks this.
    FRACTIONAL_UNITS = (Unit.METRE, Unit.LITRE)

    code = models.CharField(
        max_length=30, unique=True,
        help_text="Your own short product code, e.g. RO-75G. Must be unique.",
    )
    name = models.CharField(max_length=150)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='products')
    model_name = models.CharField(
        'model', max_length=60, blank=True,
        help_text="Manufacturer's model, if any, e.g. ROES-PH75.",
    )
    unit = models.CharField(max_length=10, choices=Unit.choices, default=Unit.PIECE)
    # Money is always Decimal (CLAUDE.md rule 1).
    buying_price = models.DecimalField(
        max_digits=12, decimal_places=2, default=0, validators=[MinValueValidator(0)],
        help_text="Usual buying price in BDT (reference only; real costs come from purchases).",
    )
    selling_price = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(0)],
        help_text="Normal selling price in BDT.",
    )
    # Owner rule (2026-12-08): every product has a fixed minimum price. Sales
    # (Stage 5) will refuse to sell below it.
    min_price = models.DecimalField(
        'minimum price', max_digits=12, decimal_places=2, validators=[MinValueValidator(0)],
        help_text="Lowest price this product may ever be sold for, in BDT.",
    )
    is_active = models.BooleanField(default=True, help_text="Untick instead of deleting.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.CheckConstraint(condition=Q(min_price__gte=0), name='product_min_price_not_negative'),
            models.CheckConstraint(condition=Q(min_price__lte=models.F('selling_price')),
                                   name='product_min_price_not_above_selling_price'),
            models.CheckConstraint(condition=Q(buying_price__gte=0), name='product_buying_price_not_negative'),
            models.CheckConstraint(condition=Q(selling_price__gte=0), name='product_selling_price_not_negative'),
        ]

    def __str__(self):
        return f'{self.code} - {self.name}'

    @property
    def allows_fractions(self):
        """True for products sold by metre or litre (quantities like 2.5)."""
        return self.unit in self.FRACTIONAL_UNITS


class StockQuerySet(models.QuerySet):
    def visible_to(self, user):
        """Stock rows of the branches this user may see (same rule as
        `Branch.objects.visible_to`)."""
        if user.can_see_all_branches:
            return self
        return self.filter(branch_id__in=user.visible_branch_ids())


class Stock(models.Model):
    """How many units of one product one branch has right now.

    One row per (branch, product). Changed ONLY by `services.change_stock()`.
    The database itself refuses a negative quantity.
    """

    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, related_name='stock_rows')
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name='stock_rows')
    # Decimal because pipes are sold by the metre and some items by the litre
    # (owner, 2026-12-08). Pieces must still be whole numbers: the service checks.
    quantity = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    updated_at = models.DateTimeField(auto_now=True)

    objects = StockQuerySet.as_manager()

    class Meta:
        ordering = ['branch__name', 'product__name']
        constraints = [
            models.UniqueConstraint(fields=['branch', 'product'], name='one_stock_row_per_branch_product'),
            # The last line of defence for "stock never goes negative".
            models.CheckConstraint(condition=Q(quantity__gte=0), name='stock_quantity_not_negative'),
        ]

    def __str__(self):
        return f'{self.branch} / {self.product}: {self.quantity}'


class StockMovementQuerySet(models.QuerySet):
    def visible_to(self, user):
        if user.can_see_all_branches:
            return self
        return self.filter(branch_id__in=user.visible_branch_ids())

    # Movements are history: they are never changed or removed in bulk either.
    def update(self, **kwargs):
        raise ValidationError('Stock movements cannot be changed. Record a new adjustment instead.')

    def delete(self):
        raise ValidationError('Stock movements cannot be deleted. Record a new adjustment instead.')


class StockMovement(models.Model):
    """One change to one branch's stock of one product: the "why" behind
    every number in `Stock`.

    Append-only: once saved it can never be edited or deleted (CLAUDE.md
    rule 4). A mistake is corrected by a new adjustment with a reason.
    """

    class Type(models.TextChoices):
        OPENING = 'opening', 'Opening stock'
        ADJUSTMENT = 'adjustment', 'Adjustment'
        # Used by later stages (purchases, transfers, sales, returns):
        PURCHASE = 'purchase', 'Purchase'
        PURCHASE_REVERSAL = 'purchase_reversal', 'Purchase reversal'
        TRANSFER_OUT = 'transfer_out', 'Transfer out'
        TRANSFER_IN = 'transfer_in', 'Transfer in'
        TRANSFER_RETURN = 'transfer_return', 'Transfer returned to sender'
        SALE = 'sale', 'Sale'
        RETURN = 'return', 'Customer return'

    branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, related_name='stock_movements')
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name='stock_movements')
    movement_type = models.CharField(max_length=20, choices=Type.choices)
    quantity_change = models.DecimalField(
        max_digits=12, decimal_places=2, help_text="Positive = stock in, negative = stock out.")
    quantity_after = models.DecimalField(
        max_digits=12, decimal_places=2, help_text="Branch stock of this product right after this movement.")
    reason = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='stock_movements')
    created_at = models.DateTimeField(auto_now_add=True)

    objects = StockMovementQuerySet.as_manager()

    class Meta:
        ordering = ['-created_at', '-pk']
        indexes = [models.Index(fields=['branch', 'product', 'created_at'], name='movement_branch_product_time')]
        constraints = [
            models.CheckConstraint(condition=~Q(quantity_change=0), name='movement_change_not_zero'),
            models.CheckConstraint(condition=Q(quantity_after__gte=0), name='movement_after_not_negative'),
            # Opening stock is entered only once per branch and product.
            models.UniqueConstraint(
                fields=['branch', 'product'], condition=Q(movement_type='opening'),
                name='one_opening_per_branch_product',
            ),
            # A manual adjustment must say why.
            models.CheckConstraint(
                condition=~Q(movement_type='adjustment') | ~Q(reason=''),
                name='adjustment_needs_reason',
            ),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('Stock movements cannot be changed. Record a new adjustment instead.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Stock movements cannot be deleted. Record a new adjustment instead.')

    def __str__(self):
        return f'{self.get_movement_type_display()} {self.quantity_change:+} {self.product.code} @ {self.branch}'
