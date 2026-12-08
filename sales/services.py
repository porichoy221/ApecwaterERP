"""Business actions for sales and customer payments. Views call these;
nothing else creates sales, payments, allocations or ledger lines.

Every action checks permission again (role AND branch), runs in one
database transaction, locks the customer row so two payments or sales for
the same customer are worked out one after the other, and changes stock
only through `inventory.services.change_stock()`.
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Sum

from common.choices import PaymentMethod
from customers.models import Customer
from inventory import services as inventory_services
from inventory.models import StockMovement
from purchasing.models import PurchaseItem
from .models import (
    CustomerLedgerEntry, CustomerPayment, InvoiceCounter, PaymentAllocation, Sale, SaleItem,
)

ZERO = Decimal('0.00')
CENT = Decimal('0.01')
HUNDRED = Decimal('100')


class SaleError(Exception):
    """A sale or payment that cannot be done. The message is shown to the user."""


# --- Inputs -------------------------------------------------------------------

PERCENT, AMOUNT = 'percent', 'amount'


@dataclass
class Discount:
    """A discount typed by the user: `kind` is 'percent' or 'amount' (taka)."""
    kind: str = AMOUNT
    value: Decimal = ZERO

    def amount_of(self, base):
        """The discount in taka on `base`, rounded to the paisa."""
        value = money(self.value, 'Discount')
        if value < 0:
            raise SaleError('A discount cannot be negative.')
        if self.kind == PERCENT:
            if value > HUNDRED:
                raise SaleError('A percentage discount cannot be more than 100%.')
            amount = (base * value / HUNDRED).quantize(CENT, rounding=ROUND_HALF_UP)
        elif self.kind == AMOUNT:
            amount = value
        else:
            raise SaleError('Unknown discount type.')
        if amount > base:
            raise SaleError(f'A discount of {amount} is more than the amount {base}.')
        return amount


@dataclass
class Line:
    """One product the customer is buying."""
    product: object
    quantity: Decimal
    unit_price: Decimal = None          # None = the product's selling price
    discount: Discount = None
    is_free: bool = False


def money(value, label='Amount'):
    if isinstance(value, float):
        raise SaleError(f'{label} must be an exact number, never float.')
    value = Decimal(value)
    if value != value.quantize(CENT):
        raise SaleError(f'{label} can have at most 2 decimal places.')
    return value


# --- Permission checks --------------------------------------------------------

def check_can_sell(user, branch):
    if not (user.can_sell and user.can_work_at_branch(branch)):
        raise PermissionDenied(f'You are not allowed to sell at {branch}.')


def check_can_receive_payment(user, branch):
    if not (user.can_receive_payment and user.can_work_at_branch(branch)):
        raise PermissionDenied(f'You are not allowed to receive payments at {branch}.')


# --- Read helpers ---------------------------------------------------------------

def customer_balance(customer, branch):
    """What `customer` owes at `branch` (negative = advance). Dues are
    separate per branch (D-12)."""
    total = CustomerLedgerEntry.objects.filter(customer=customer, branch=branch).aggregate(s=Sum('amount'))['s']
    return total or ZERO


def amount_paid(sale):
    return sale.allocations.aggregate(s=Sum('amount'))['s'] or ZERO


def amount_due(sale):
    return sale.total - amount_paid(sale)


def unallocated(payment):
    """The part of a payment not yet used for any invoice (= advance)."""
    used = payment.allocations.aggregate(s=Sum('amount'))['s'] or ZERO
    return payment.amount - used


def latest_purchase_cost(product):
    """Cost method (owner, 2026-12-08; D-21): the unit cost of the latest
    purchase of this product (not reversed), company-wide. Falls back to the
    product's reference buying price if it was never purchased."""
    cost = (PurchaseItem.objects
            .filter(product=product, purchase__reversal__isnull=True)
            .order_by('-purchase__purchase_date', '-purchase__pk')
            .values_list('unit_cost', flat=True).first())
    return cost if cost is not None else product.buying_price


# --- Allocation (which invoices a payment paid) ---------------------------------

def _open_sales(customer, branch):
    """Invoices with something still due at this branch, oldest first."""
    for sale in Sale.objects.filter(customer=customer, branch=branch).order_by('created_at', 'pk'):
        due = amount_due(sale)
        if due > 0:
            yield sale, due


def _allocate_oldest_first(payment, amount):
    """Use up to `amount` of `payment` on the oldest unpaid invoices at its
    branch (default allocation order, PENDING CONFIRMATION). What is left
    stays unallocated: an advance."""
    for sale, due in _open_sales(payment.customer, payment.branch):
        if amount <= 0:
            break
        used = min(due, amount)
        PaymentAllocation.objects.create(payment=payment, sale=sale, amount=used)
        amount -= used


def _apply_advances(sale):
    """Use the customer's earlier advance at this branch on this new sale
    (PA-05: an advance is applied automatically)."""
    due = amount_due(sale)
    earlier = CustomerPayment.objects.filter(customer=sale.customer, branch=sale.branch).exclude(sale=sale)
    for payment in earlier.order_by('created_at', 'pk'):
        if due <= 0:
            break
        free = unallocated(payment)
        if free > 0:
            used = min(free, due)
            PaymentAllocation.objects.create(payment=payment, sale=sale, amount=used)
            due -= used


def _record_payment(*, user, branch, customer, amount, method, sale=None, note=''):
    if method not in PaymentMethod.values:
        raise SaleError('Choose a valid payment method.')
    payment = CustomerPayment.objects.create(
        branch=branch, customer=customer, sale=sale, amount=amount, method=method,
        note=note.strip(), received_by=user)
    if customer is not None:
        CustomerLedgerEntry.objects.create(
            customer=customer, branch=branch, entry_type=CustomerLedgerEntry.Type.PAYMENT,
            amount=-amount, payment=payment, created_by=user)
    return payment


# --- Sale -----------------------------------------------------------------------

def _price_lines(lines):
    """Check every line and work out its money. Returns a list of dicts."""
    if not lines:
        raise SaleError('A sale needs at least one item.')
    priced, seen = [], set()
    for line in lines:
        product = line.product
        if product.pk in seen:
            raise SaleError(f'{product.code} is listed twice. Put it on one line.')
        seen.add(product.pk)
        if not product.is_active:
            raise SaleError(f'{product.code} is inactive and cannot be sold.')
        quantity = inventory_services.clean_quantity(product, line.quantity)
        if quantity <= 0:
            raise SaleError(f'Quantity of {product.code} must be more than zero.')
        unit_price = product.selling_price if line.unit_price is None else money(line.unit_price, 'Price')
        gross = (quantity * unit_price).quantize(CENT, rounding=ROUND_HALF_UP)

        if line.is_free:
            # Free item (D-20): normal price, discount = the whole line.
            discount = gross
        else:
            discount = (line.discount or Discount()).amount_of(gross)
            # Minimum price (D-18): checked on the price after the line discount.
            minimum = (product.min_price * quantity).quantize(CENT, rounding=ROUND_HALF_UP)
            if gross - discount < minimum:
                raise SaleError(
                    f'{product.code}: {gross - discount} is below the minimum price '
                    f'({product.min_price} per {product.get_unit_display().lower()}, {minimum} for this line).')
        priced.append(dict(product=product, quantity=quantity, unit_price=unit_price,
                           gross=gross, discount=discount, total=gross - discount,
                           is_free=line.is_free, minimum=ZERO if line.is_free else minimum))
    return priced


def _next_invoice_no(branch):
    """`<branch code>-<6-digit running number>`, e.g. HB-000142. The counter
    row stays locked until the sale's transaction ends (C-8)."""
    counter, _ = InvoiceCounter.objects.get_or_create(branch=branch)
    counter = InvoiceCounter.objects.select_for_update().get(pk=counter.pk)
    counter.last_number += 1
    counter.save(update_fields=['last_number'])
    return f'{branch.code}-{counter.last_number:06d}'


def create_sale(*, user, branch, customer, lines, invoice_discount=None, payments=(), note=''):
    """Save a sale: invoice, lines, stock out, ledger line, payments and
    which invoices they paid, all in one transaction (BUSINESS_RULES 4.2).

    `lines`: list of `Line`. `invoice_discount`: a `Discount` on the whole
    invoice. `payments`: list of (method, amount); several methods allowed.
    `customer` may be None for a walk-in sale, which must be paid in full.
    Unpaid = due at this branch; overpaid = advance at this branch.
    """
    check_can_sell(user, branch)
    if not branch.is_active:
        raise SaleError(f'{branch} is inactive.')
    if customer is not None and not customer.is_active:
        raise SaleError(f'{customer} is inactive.')

    priced = _price_lines(lines)
    subtotal = sum((p['gross'] for p in priced), ZERO)
    line_discounts = sum((p['discount'] for p in priced), ZERO)
    after_lines = subtotal - line_discounts
    inv_discount = (invoice_discount or Discount()).amount_of(after_lines)
    total = after_lines - inv_discount
    minimum_total = sum((p['minimum'] for p in priced), ZERO)
    if inv_discount and total < minimum_total:
        raise SaleError(f'With the invoice discount the total {total} is below the minimum '
                        f'prices of the items ({minimum_total}).')

    clean_payments = []
    for method, amount in payments:
        amount = money(amount, 'Payment')
        if amount <= 0:
            raise SaleError('Each payment must be more than zero.')
        clean_payments.append((method, amount))
    paid = sum((amount for _, amount in clean_payments), ZERO)
    if customer is None and paid != total:
        raise SaleError(f'A walk-in sale must be paid in full: total {total}, paid {paid}. '
                        'Choose a customer to leave a due or an advance.')

    with transaction.atomic():
        if customer is not None:
            Customer.objects.select_for_update().get(pk=customer.pk)
        sale = Sale.objects.create(
            branch=branch, invoice_no=_next_invoice_no(branch), customer=customer, salesman=user,
            subtotal=subtotal, line_discount_total=line_discounts, invoice_discount=inv_discount,
            total=total, note=note.strip())
        for p in sorted(priced, key=lambda p: p['product'].pk):
            SaleItem.objects.create(
                sale=sale, product=p['product'], quantity=p['quantity'], unit_price=p['unit_price'],
                line_discount=p['discount'], line_total=p['total'], is_free=p['is_free'],
                unit_cost=latest_purchase_cost(p['product']))
            # Stock checked and reduced in the same transaction (raises
            # InsufficientStock and rolls the whole sale back if short).
            inventory_services.change_stock(
                branch=branch, product=p['product'], change=-p['quantity'],
                movement_type=StockMovement.Type.SALE, user=user, reason=f'Sale {sale.invoice_no}')
        if customer is not None and total > 0:
            CustomerLedgerEntry.objects.create(
                customer=customer, branch=branch, entry_type=CustomerLedgerEntry.Type.SALE,
                amount=total, sale=sale, created_by=user)
        # Earlier advance first (PA-05), then today's payments.
        if customer is not None:
            _apply_advances(sale)
        for method, amount in clean_payments:
            payment = _record_payment(user=user, branch=branch, customer=customer, amount=amount,
                                      method=method, sale=sale, note=f'With sale {sale.invoice_no}')
            used = min(amount, amount_due(sale))
            if used > 0:
                PaymentAllocation.objects.create(payment=payment, sale=sale, amount=used)
            if customer is not None and amount - used > 0:
                _allocate_oldest_first(payment, amount - used)  # old dues, then advance
    return sale


# --- Payments -------------------------------------------------------------------

def receive_payment(*, user, branch, customer, amount, method, note=''):
    """Money from a customer at `branch`: pays that branch's oldest dues
    first; anything left is an advance at that branch. Old dues can only be
    paid at the branch that owns them (PA-07), because only that branch's
    invoices are used."""
    check_can_receive_payment(user, branch)
    amount = money(amount)
    if amount <= 0:
        raise SaleError('Amount must be more than zero.')
    if not customer.is_active:
        raise SaleError(f'{customer} is inactive.')
    with transaction.atomic():
        Customer.objects.select_for_update().get(pk=customer.pk)
        payment = _record_payment(user=user, branch=branch, customer=customer,
                                  amount=amount, method=method, note=note)
        _allocate_oldest_first(payment, amount)
    return payment
