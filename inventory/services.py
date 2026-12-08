"""Business actions for inventory.

`change_stock()` is the ONLY function in the whole project that changes a
branch's stock (CLAUDE.md rule 2). Opening stock, adjustments, and in later
stages purchases, transfers, sales and returns all call it. Because there is
one door, the safety checks below can never be skipped:

1. it runs inside one database transaction (stock row + movement together);
2. it locks the stock row (`select_for_update`) so two people cannot take
   the last unit at the same moment;
3. it refuses to go below zero (and the database refuses too);
4. it always writes a `StockMovement` saying who, what and why.
"""

from decimal import Decimal, InvalidOperation

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction

from audit.services import record as audit
from .models import Stock, StockMovement


class StockError(Exception):
    """A stock action that cannot be done. The message is shown to the user."""


class InsufficientStock(StockError):
    """Taking out more than the branch has."""


def clean_quantity(product, quantity):
    """Turn `quantity` into an exact Decimal with at most 2 decimals, and
    make sure pieces, sets, boxes... are whole numbers. Metres and litres
    may have decimals (Product.allows_fractions)."""
    if isinstance(quantity, float):
        raise StockError('Quantities must be exact numbers (Decimal or int), never float.')
    try:
        quantity = Decimal(quantity)
    except (InvalidOperation, TypeError):
        raise StockError(f'{quantity!r} is not a valid quantity.')
    if quantity != quantity.quantize(Decimal('0.01')):
        raise StockError('Quantities can have at most 2 decimal places.')
    if not product.allows_fractions and quantity != quantity.to_integral_value():
        raise StockError(
            f'{product.code} is counted in whole units ({product.get_unit_display()}); '
            f'{quantity} is not a whole number.')
    return quantity


def check_can_change_stock(user, branch):
    """Raise PermissionDenied unless `user` may enter opening stock or
    adjustments at `branch`. Pages check the role too; this is the second,
    unskippable check (CLAUDE.md rule 11)."""
    if not (user.can_change_stock and user.can_work_at_branch(branch)):
        raise PermissionDenied(f'You are not allowed to change stock at {branch}.')


def change_stock(*, branch, product, change, movement_type, user, reason=''):
    """Add (`change` > 0) or remove (`change` < 0) units of `product` at
    `branch`, and record why. Returns the new `StockMovement`.

    Raises `InsufficientStock` if the result would be below zero; in that
    case nothing at all is saved.
    """
    change = clean_quantity(product, change)
    if change == 0:
        raise StockError('The quantity cannot be zero.')

    with transaction.atomic():
        # Make sure the row exists, then lock it until the transaction ends.
        # A second request for the same branch+product waits here.
        stock, _ = Stock.objects.get_or_create(branch=branch, product=product)
        stock = Stock.objects.select_for_update().get(pk=stock.pk)

        new_quantity = stock.quantity + change
        if new_quantity < 0:
            raise InsufficientStock(
                f'Not enough stock of {product.code} at {branch}: '
                f'{stock.quantity} available, {-change} requested.'
            )

        stock.quantity = new_quantity
        stock.save(update_fields=['quantity', 'updated_at'])
        return StockMovement.objects.create(
            branch=branch, product=product, movement_type=movement_type,
            quantity_change=change, quantity_after=new_quantity,
            reason=reason, created_by=user,
        )


def enter_opening_stock(*, user, branch, product, quantity, note=''):
    """Record the stock a branch already has when it starts using the system.
    Allowed once per branch and product (the database enforces it too)."""
    check_can_change_stock(user, branch)
    quantity = clean_quantity(product, quantity)
    if quantity <= 0:
        raise StockError('Opening quantity must be more than zero.')
    if not product.is_active:
        raise StockError(f'{product} is inactive.')
    if not branch.is_active:
        raise StockError(f'{branch} is inactive.')
    if StockMovement.objects.filter(
            branch=branch, product=product, movement_type=StockMovement.Type.OPENING).exists():
        raise StockError(
            f'Opening stock for {product.code} at {branch} was already entered. '
            'Use an adjustment (with a reason) to correct it.')
    try:
        with transaction.atomic():
            movement = change_stock(
                branch=branch, product=product, change=quantity,
                movement_type=StockMovement.Type.OPENING, user=user, reason=note.strip(),
            )
            audit(user=user, action='stock.opening', obj=movement, details={'product': product.code,
                                                                            'quantity': quantity})
            return movement
    except IntegrityError:
        # Two people entered the same opening stock at the same moment;
        # the database unique rule stopped the second one.
        raise StockError(f'Opening stock for {product.code} at {branch} was already entered.')


def adjust_stock(*, user, branch, product, change, reason):
    """Manual correction (count difference, damage, loss...). A written
    reason is required (BUSINESS_RULES.md 2.4)."""
    check_can_change_stock(user, branch)
    reason = (reason or '').strip()
    if not reason:
        raise StockError('A reason is required for every stock adjustment.')
    with transaction.atomic():
        movement = change_stock(
            branch=branch, product=product, change=change,
            movement_type=StockMovement.Type.ADJUSTMENT, user=user, reason=reason,
        )
        audit(user=user, action='stock.adjusted', obj=movement, reason=reason,
              details={'product': product.code, 'change': movement.quantity_change})
    return movement
