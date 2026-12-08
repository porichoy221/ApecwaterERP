"""Business actions for purchasing. Views call these; nothing else creates
purchases, payments or ledger lines.

Every action:
- checks permission again (role AND branch; CLAUDE.md rule 11),
- runs in one database transaction (all or nothing),
- changes stock only through `inventory.services.change_stock`,
- never edits or deletes an old record; mistakes are reversed with a reason.

Supplier balances are company-wide (DECISIONS.md D-19).
"""

from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Sum

from audit.services import record as audit
from inventory import services as inventory_services
from inventory.models import StockMovement
from .models import (
    PaymentMethod, Purchase, PurchaseItem, PurchaseReversal, Supplier,
    SupplierLedgerEntry, SupplierPayment, SupplierPaymentReversal,
)

ZERO = Decimal('0.00')
CENT = Decimal('0.01')


class PurchasingError(Exception):
    """A purchasing action that cannot be done. The message is shown to the user."""


# --- Permission checks ------------------------------------------------------

def check_can_purchase(user, branch):
    if not (user.can_purchase and user.can_work_at_branch(branch)):
        raise PermissionDenied(f'You are not allowed to enter purchases or payments for {branch}.')


def check_can_reverse(user, branch):
    if not (user.can_reverse and user.can_work_at_branch(branch)):
        raise PermissionDenied(f'Only the Owner or a Manager of {branch} can reverse this.')


# --- Balances ---------------------------------------------------------------

def supplier_balance(supplier):
    """What the company owes `supplier` right now (positive = we owe)."""
    total = SupplierLedgerEntry.objects.filter(supplier=supplier).aggregate(s=Sum('amount'))['s']
    return total or ZERO


def _money(value, field_name):
    if isinstance(value, float):
        raise PurchasingError(f'{field_name} must be an exact number, never float.')
    value = Decimal(value)
    if value != value.quantize(CENT):
        raise PurchasingError(f'{field_name} can have at most 2 decimal places.')
    return value


def _require_reason(reason):
    reason = (reason or '').strip()
    if not reason:
        raise PurchasingError('A reason is required.')
    return reason


def _lock_supplier(supplier):
    """Lock the supplier row until the transaction ends, so two payments to
    the same supplier are checked one after the other (no double payment)."""
    return Supplier.objects.select_for_update().get(pk=supplier.pk)


# --- Suppliers ---------------------------------------------------------------

@transaction.atomic
def find_or_create_supplier(*, user, name, phone='', email=''):
    """Return (supplier, created) for a supplier typed on the purchase page
    (owner request 2026-12-08, D-31). The same name (any capitals) gives the
    existing supplier; otherwise a new one is added and audited."""
    if not user.can_purchase:
        raise PermissionDenied('You are not allowed to add suppliers.')
    name = ' '.join((name or '').split())
    if not name:
        raise PurchasingError('Type the supplier name.')
    existing = Supplier.objects.filter(name__iexact=name).first()
    if existing is not None:
        if not existing.is_active:
            raise PurchasingError(f'Supplier "{existing.name}" is marked inactive. Reactivate it first.')
        return existing, False
    supplier = Supplier(name=name, phone=(phone or '').strip(), email=(email or '').strip())
    supplier.full_clean()
    supplier.save()
    audit(user=user, action='supplier.create', obj=supplier, description=supplier.name,
          details={'phone': supplier.phone, 'email': supplier.email, 'source': 'purchase'})
    return supplier, True


# --- Purchases --------------------------------------------------------------

def create_purchase(*, user, branch, supplier, items, purchase_date, bill_no='', note='',
                    paid_amount=ZERO, payment_method=None):
    """Save a supplier bill: the purchase, its lines, the stock increase and
    the amount owed, all in one transaction. `items` is a list of
    (product, quantity, unit_cost). Optionally record a payment made now.
    """
    check_can_purchase(user, branch)
    if not branch.is_active:
        raise PurchasingError(f'{branch} is inactive.')
    if not supplier.is_active:
        raise PurchasingError(f'{supplier} is inactive.')
    if not items:
        raise PurchasingError('A purchase needs at least one item.')

    lines = []
    seen = set()
    for product, quantity, unit_cost in items:
        if product.pk in seen:
            raise PurchasingError(f'{product.code} is listed twice. Put it on one line.')
        seen.add(product.pk)
        quantity = inventory_services.clean_quantity(product, quantity)
        if quantity <= 0:
            raise PurchasingError(f'Quantity of {product.code} must be more than zero.')
        unit_cost = _money(unit_cost, 'Unit cost')
        if unit_cost < 0:
            raise PurchasingError(f'Unit cost of {product.code} cannot be negative.')
        line_total = (quantity * unit_cost).quantize(CENT)
        lines.append((product, quantity, unit_cost, line_total))

    total = sum((line[3] for line in lines), ZERO)
    if total <= 0:
        raise PurchasingError('The purchase total must be more than zero.')
    paid_amount = _money(paid_amount or ZERO, 'Amount paid')
    if paid_amount < 0:
        raise PurchasingError('Amount paid cannot be negative.')
    if paid_amount > 0 and not payment_method:
        raise PurchasingError('Choose how the payment was made.')

    with transaction.atomic():
        _lock_supplier(supplier)
        purchase = Purchase.objects.create(
            branch=branch, supplier=supplier, bill_no=bill_no.strip(),
            purchase_date=purchase_date, total=total, note=note.strip(), created_by=user)
        # Same product order every time, so two purchases never wait on
        # each other's stock rows in opposite order (deadlock).
        for product, quantity, unit_cost, line_total in sorted(lines, key=lambda l: l[0].pk):
            PurchaseItem.objects.create(purchase=purchase, product=product, quantity=quantity,
                                        unit_cost=unit_cost, line_total=line_total)
            inventory_services.change_stock(
                branch=branch, product=product, change=quantity,
                movement_type=StockMovement.Type.PURCHASE, user=user,
                reason=f'Purchase #{purchase.pk} from {supplier}')
        SupplierLedgerEntry.objects.create(
            supplier=supplier, branch=branch, entry_type=SupplierLedgerEntry.Type.PURCHASE,
            amount=total, purchase=purchase, created_by=user)
        if paid_amount > 0:
            _pay(user=user, branch=branch, supplier=supplier, amount=paid_amount,
                 method=payment_method, paid_on=purchase_date, purchase=purchase,
                 note=f'Paid with purchase #{purchase.pk}')
        audit(user=user, action='purchase.created', obj=purchase,
              details={'supplier': supplier, 'total': total, 'paid_now': paid_amount})
    return purchase


def reverse_purchase(*, user, purchase, reason):
    """Cancel a purchase entered by mistake: take its stock back out and
    remove what it added to the supplier balance. Refused if the goods are
    no longer in stock (already sold or moved)."""
    check_can_reverse(user, purchase.branch)
    reason = _require_reason(reason)
    with transaction.atomic():
        _lock_supplier(purchase.supplier)
        purchase = Purchase.objects.get(pk=purchase.pk)
        if purchase.is_reversed:
            raise PurchasingError(f'Purchase #{purchase.pk} was already reversed.')
        PurchaseReversal.objects.create(purchase=purchase, reason=reason, created_by=user)
        for item in purchase.items.select_related('product').order_by('product_id'):
            try:
                inventory_services.change_stock(
                    branch=purchase.branch, product=item.product, change=-item.quantity,
                    movement_type=StockMovement.Type.PURCHASE_REVERSAL, user=user,
                    reason=f'Reversal of purchase #{purchase.pk}: {reason}')
            except inventory_services.InsufficientStock as error:
                raise PurchasingError(
                    f'Cannot reverse purchase #{purchase.pk}: {error} '
                    'Some of these goods were already sold or moved.') from error
        SupplierLedgerEntry.objects.create(
            supplier=purchase.supplier, branch=purchase.branch,
            entry_type=SupplierLedgerEntry.Type.PURCHASE_REVERSAL,
            amount=-purchase.total, purchase=purchase, created_by=user)
        audit(user=user, action='purchase.reversed', obj=purchase, reason=reason, details={'total': purchase.total})
    return purchase


# --- Payments ---------------------------------------------------------------

def _pay(*, user, branch, supplier, amount, method, paid_on, purchase=None, note=''):
    """Record a payment. The caller has checked permission and holds the
    supplier lock inside a transaction."""
    if method not in PaymentMethod.values:
        raise PurchasingError('Choose a valid payment method.')
    owed = supplier_balance(supplier)
    if amount > owed:
        # Default: no advance payments to suppliers (PENDING CONFIRMATION).
        raise PurchasingError(
            f'Payment of {amount} is more than the {max(owed, ZERO)} the company owes {supplier}.')
    payment = SupplierPayment.objects.create(
        branch=branch, supplier=supplier, amount=amount, method=method, paid_on=paid_on,
        purchase=purchase, note=note.strip(), created_by=user)
    SupplierLedgerEntry.objects.create(
        supplier=supplier, branch=branch, entry_type=SupplierLedgerEntry.Type.PAYMENT,
        amount=-amount, payment=payment, created_by=user)
    return payment


def pay_supplier(*, user, branch, supplier, amount, method, paid_on, note=''):
    """Pay (part of) what the company owes a supplier, from `branch`'s money.
    Any branch may pay, because the balance is company-wide (D-19)."""
    check_can_purchase(user, branch)
    amount = _money(amount, 'Amount')
    if amount <= 0:
        raise PurchasingError('Amount must be more than zero.')
    with transaction.atomic():
        _lock_supplier(supplier)
        payment = _pay(user=user, branch=branch, supplier=supplier, amount=amount,
                       method=method, paid_on=paid_on, note=note)
        audit(user=user, action='supplier_payment.created', obj=payment,
              details={'supplier': supplier, 'amount': amount, 'method': method})
        return payment


def reverse_supplier_payment(*, user, payment, reason):
    """Cancel a payment entered by mistake: the amount is owed again."""
    check_can_reverse(user, payment.branch)
    reason = _require_reason(reason)
    with transaction.atomic():
        _lock_supplier(payment.supplier)
        payment = SupplierPayment.objects.get(pk=payment.pk)
        if payment.is_reversed:
            raise PurchasingError(f'Payment #{payment.pk} was already reversed.')
        SupplierPaymentReversal.objects.create(payment=payment, reason=reason, created_by=user)
        SupplierLedgerEntry.objects.create(
            supplier=payment.supplier, branch=payment.branch,
            entry_type=SupplierLedgerEntry.Type.PAYMENT_REVERSAL,
            amount=payment.amount, payment=payment, created_by=user)
        audit(user=user, action='supplier_payment.reversed', obj=payment, reason=reason,
              details={'amount': payment.amount})
    return payment
