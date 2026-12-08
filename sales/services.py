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
from django.utils import timezone

from audit.services import record as audit
from common.choices import PaymentMethod
from customers.models import Customer
from inventory import services as inventory_services
from inventory.models import StockMovement
from purchasing.models import PurchaseItem
from .models import (
    RETURN_CREDIT, CustomerLedgerEntry, CustomerPayment, CustomerPaymentReversal, InvoiceCounter, PaymentAllocation,
    Sale, SaleItem, SaleReturn, SaleReturnItem,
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
    """Allocations of payments that were not reversed (Stage 10)."""
    return (sale.allocations.filter(payment__reversal__isnull=True)
            .aggregate(s=Sum('amount'))['s'] or ZERO)


def amount_returned(sale):
    """The part of approved returns that lowered this invoice's due."""
    return (sale.returns.filter(status=SaleReturn.Status.APPROVED)
            .aggregate(s=Sum('applied_to_invoice'))['s'] or ZERO)


def amount_due(sale):
    return sale.total - amount_paid(sale) - amount_returned(sale)


def item_net_values(sale):
    """What the customer really paid for each line: the line total minus its
    share of the invoice discount (shared in proportion to line totals).
    The shares are rounded to the paisa and the last line takes the
    rounding difference, so the values always add up to `sale.total`.
    Used to work out how much a returned item is worth (Stage 7). A free
    item is worth 0. Returns {sale_item_id: value}."""
    items = list(sale.items.order_by('pk'))
    base = sum((i.line_total for i in items), ZERO)
    values, left = {}, sale.total
    for n, item in enumerate(items):
        if n == len(items) - 1:
            value = left
        elif base == 0:
            value = ZERO
        else:
            value = (sale.total * item.line_total / base).quantize(CENT, rounding=ROUND_HALF_UP)
        values[item.pk] = value
        left -= value
    return values


def unallocated(payment):
    """The part of a payment not yet used for any invoice (= advance).
    A reversed payment has nothing left."""
    if CustomerPaymentReversal.objects.filter(payment_id=payment.pk).exists():
        return ZERO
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


def _record_payment(*, user, branch, customer, amount, method, sale=None, note='', sale_return=None):
    if sale_return is not None:
        method = RETURN_CREDIT   # not money received: the value of returned goods
    elif method not in PaymentMethod.values:
        raise SaleError('Choose a valid payment method.')
    payment = CustomerPayment.objects.create(
        branch=branch, customer=customer, sale=sale, amount=amount, method=method,
        note=note.strip(), received_by=user, sale_return=sale_return)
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
        audit(user=user, action='sale.created', obj=sale, description=sale.invoice_no,
              details={'customer': customer, 'total': total, 'paid': paid,
                       'free_items': [p['product'].code for p in priced if p['is_free']]})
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
        audit(user=user, action='payment.received', obj=payment, details={'customer': customer, 'amount': amount,
                                                                          'method': method})
    return payment


# --- Returns and exchanges (Stage 7, D-25) ---------------------------------------

@dataclass
class ReturnLine:
    """How much of one invoice line comes back, and in what condition."""
    sale_item: object
    quantity: Decimal
    condition: str = SaleReturnItem.Condition.RESTOCK


def _num(quantity):
    """2.00 -> '2', 1.50 -> '1.5' (for messages)."""
    return f'{quantity.normalize():f}'


def check_can_request_return(user, branch):
    if not (user.can_sell and user.can_work_at_branch(branch)):
        raise PermissionDenied(f'You are not allowed to take returns at {branch}.')


def check_can_approve_return(user, branch):
    if not (user.can_reverse and user.can_work_at_branch(branch)):
        raise PermissionDenied(f'Only the Owner or a Manager of {branch} can approve returns.')


def quantity_returned(sale_item, include_pending=True):
    """How much of this invoice line is already returned (or waiting)."""
    statuses = [SaleReturn.Status.APPROVED] + ([SaleReturn.Status.PENDING] if include_pending else [])
    return (sale_item.return_items.filter(sale_return__status__in=statuses)
            .aggregate(s=Sum('quantity'))['s'] or ZERO)


def return_credit(sale_item, quantity, net_value):
    """What `quantity` of this line is worth: the share of what the customer
    really paid for the line (`net_value`, see item_net_values). When the
    last of the line comes back it gets exactly what is left, so the
    returns of a line never add up to more or less than was paid."""
    earlier = (sale_item.return_items.exclude(sale_return__status=SaleReturn.Status.REJECTED)
               .aggregate(s=Sum('credit'))['s'] or ZERO)
    if quantity_returned(sale_item) + quantity == sale_item.quantity:
        return net_value - earlier
    return (net_value * quantity / sale_item.quantity).quantize(CENT, rounding=ROUND_HALF_UP)


def create_return(*, user, sale, lines, settlement, refund_method='', customer=None, note='', is_reversal=False,
                  is_exchange=False):
    """Enter a return for `sale` at the sale's own branch (owner, 2026-12-08).

    `lines`: list of `ReturnLine`. `settlement`: SaleReturn.Settlement.
    `customer`: only for a walk-in sale kept as credit (who gets it).
    `is_exchange`: the customer takes other items; the value is kept as
    credit (D-32) and the next sale for this customer at the branch uses it.
    An Owner or Manager's return is approved at once; a salesman's waits.
    """
    if is_exchange:
        settlement = SaleReturn.Settlement.CREDIT
    branch = sale.branch
    check_can_request_return(user, branch)
    if not lines:
        raise SaleError('Choose at least one item to return.')
    if settlement not in SaleReturn.Settlement.values:
        raise SaleError('Choose what happens to the money.')
    if settlement == SaleReturn.Settlement.REFUND:
        if refund_method not in PaymentMethod.values:
            raise SaleError('Choose how the money is given back.')
    else:
        refund_method = ''
    if sale.customer is not None:
        customer = sale.customer
    elif settlement == SaleReturn.Settlement.CREDIT and customer is None:
        raise SaleError('This was a walk-in sale. Enter the customer who keeps the credit, '
                        'or give the money back.')

    with transaction.atomic():
        # Lock the sale so two returns of the same items are checked one after the other.
        Sale.objects.select_for_update().get(pk=sale.pk)
        values = item_net_values(sale)
        priced, seen = [], set()
        for line in lines:
            item = line.sale_item
            if item.sale_id != sale.pk:
                raise SaleError('A returned item must come from this invoice.')
            if item.pk in seen:
                raise SaleError(f'{item.product.code} is listed twice.')
            seen.add(item.pk)
            if line.condition not in SaleReturnItem.Condition.values:
                raise SaleError('Choose the condition of each returned item.')
            quantity = inventory_services.clean_quantity(item.product, line.quantity)
            if quantity <= 0:
                raise SaleError(f'Quantity of {item.product.code} must be more than zero.')
            left = item.quantity - quantity_returned(item)
            if quantity > left:
                raise SaleError(f'Only {_num(left)} of {item.product.code} can still be returned '
                                f'(sold {_num(item.quantity)}, already returned or waiting for approval '
                                f'{_num(item.quantity - left)}).')
            priced.append((item, quantity, line.condition, return_credit(item, quantity, values[item.pk])))

        sale_return = SaleReturn.objects.create(
            branch=branch, sale=sale, customer=customer, settlement=settlement, refund_method=refund_method,
            note=note.strip(), credit_total=sum((p[3] for p in priced), ZERO), requested_by=user,
            is_reversal=is_reversal, is_exchange=is_exchange)
        for item, quantity, condition, credit in priced:
            SaleReturnItem.objects.create(sale_return=sale_return, sale_item=item, quantity=quantity,
                                          condition=condition, credit=credit)
        audit(user=user, action='return.created', obj=sale_return, description=sale_return.number,
              reason=note.strip(), details={'sale': sale.invoice_no, 'value': sale_return.credit_total,
                                            'settlement': settlement, 'exchange': is_exchange})
        if user.can_reverse:
            _approve(sale_return, user)
    return sale_return


def approve_return(*, user, sale_return):
    """An Owner or Manager of the branch accepts a salesman's return."""
    check_can_approve_return(user, sale_return.branch)
    with transaction.atomic():
        _approve(sale_return, user)
    return sale_return


def reject_return(*, user, sale_return, reason):
    """Refuse a waiting return: nothing changes in stock or money."""
    check_can_approve_return(user, sale_return.branch)
    reason = (reason or '').strip()
    if not reason:
        raise SaleError('A reason is required.')
    with transaction.atomic():
        locked = _lock_pending_return(sale_return)
        locked.status = SaleReturn.Status.REJECTED
        locked.decided_by, locked.decided_at, locked.rejection_reason = user, timezone.now(), reason
        locked.save(update_fields=['status', 'decided_by', 'decided_at', 'rejection_reason'])
        audit(user=user, action='return.rejected', obj=locked, description=locked.number, reason=reason)
    sale_return.refresh_from_db()
    return sale_return


def _lock_pending_return(sale_return):
    locked = SaleReturn.objects.select_for_update().get(pk=sale_return.pk)
    if not locked.is_pending:
        raise SaleError(f'Return {locked.number} is already {locked.get_status_display().lower()}.')
    return locked


def _approve(sale_return, user):
    """Stock back in, then the money (inside the caller's transaction):
    1. the value first lowers the due on the original invoice (ledger line);
    2. the rest is refunded, or kept as a return credit that pays other dues
       at this branch (oldest first) and then stays as an advance."""
    ret = _lock_pending_return(sale_return)
    sale = Sale.objects.select_for_update().get(pk=ret.sale_id)
    if ret.customer_id:
        Customer.objects.select_for_update().get(pk=ret.customer_id)
    for item in ret.items.select_related('sale_item__product').order_by('sale_item__product_id'):
        if item.condition == SaleReturnItem.Condition.RESTOCK:
            inventory_services.change_stock(
                branch=ret.branch, product=item.sale_item.product, change=item.quantity,
                movement_type=StockMovement.Type.RETURN, user=user,
                reason=f'Return {ret.number} of sale {sale.invoice_no}')

    applied = min(ret.credit_total, max(amount_due(sale), ZERO)) if sale.customer_id else ZERO
    rest = ret.credit_total - applied
    if applied > 0:
        CustomerLedgerEntry.objects.create(
            customer=sale.customer, branch=ret.branch, entry_type=CustomerLedgerEntry.Type.RETURN,
            amount=-applied, sale_return=ret, created_by=user)
    ret.applied_to_invoice = applied
    if ret.settlement == SaleReturn.Settlement.REFUND:
        ret.refunded = rest
    else:
        ret.credited = rest
    ret.status = SaleReturn.Status.APPROVED
    ret.decided_by, ret.decided_at = user, timezone.now()
    ret.save(update_fields=['applied_to_invoice', 'refunded', 'credited', 'status', 'decided_by', 'decided_at'])
    audit(user=user, action='return.approved', obj=ret, description=ret.number,
          details={'applied_to_invoice': ret.applied_to_invoice, 'refunded': ret.refunded, 'credited': ret.credited})
    if ret.credited > 0:
        payment = _record_payment(user=user, branch=ret.branch, customer=ret.customer, amount=ret.credited,
                                  method=RETURN_CREDIT, sale_return=ret,
                                  note=f'Credit from return {ret.number} of sale {sale.invoice_no}')
        _allocate_oldest_first(payment, ret.credited)   # other dues first, then advance
    sale_return.refresh_from_db()
    return ret


# --- Reversals (Stage 10) -------------------------------------------------------

def reverse_sale(*, user, sale, reason, settlement, refund_method='', customer=None):
    """Cancel a whole sale entered by mistake (Owner or Manager of the
    branch, reason required). Built as a full return of everything not yet
    returned, all back to stock, approved at once: the money first lowers
    the invoice's due, the rest is refunded or kept as credit (D-28)."""
    check_can_approve_return(user, sale.branch)
    reason = (reason or '').strip()
    if not reason:
        raise SaleError('A reason is required.')
    if sale.returns.filter(status=SaleReturn.Status.PENDING).exists():
        raise SaleError('A return of this sale is waiting for approval. Approve or reject it first.')
    lines = []
    for item in sale.items.select_related('product'):
        left = item.quantity - quantity_returned(item)
        if left > 0:
            lines.append(ReturnLine(item, left, SaleReturnItem.Condition.RESTOCK))
    if not lines:
        raise SaleError(f'Everything on {sale.invoice_no} was already returned.')
    with transaction.atomic():
        ret = create_return(user=user, sale=sale, lines=lines, settlement=settlement, refund_method=refund_method,
                            customer=customer, note=reason, is_reversal=True)
        audit(user=user, action='sale.reversed', obj=sale, description=sale.invoice_no, reason=reason,
              details={'return': ret.number, 'value': ret.credit_total})
    return ret


def reverse_payment(*, user, payment, reason):
    """Cancel a customer payment entered by mistake (Owner or Manager of the
    branch, reason required): the money is owed again (D-28)."""
    check_can_approve_return(user, payment.branch)
    reason = (reason or '').strip()
    if not reason:
        raise SaleError('A reason is required.')
    if payment.method == RETURN_CREDIT:
        raise SaleError('A return credit cannot be reversed on its own.')
    if payment.customer_id is None:
        raise SaleError('This payment belongs to a walk-in sale. Reverse the sale instead.')
    with transaction.atomic():
        Customer.objects.select_for_update().get(pk=payment.customer_id)
        if CustomerPaymentReversal.objects.filter(payment=payment).exists():
            raise SaleError(f'Payment #{payment.pk} was already reversed.')
        CustomerPaymentReversal.objects.create(payment=payment, reason=reason, created_by=user)
        CustomerLedgerEntry.objects.create(
            customer=payment.customer, branch=payment.branch, entry_type=CustomerLedgerEntry.Type.PAYMENT_REVERSAL,
            amount=payment.amount, payment=payment, created_by=user)
        audit(user=user, action='payment.reversed', obj=payment, reason=reason,
              details={'customer': payment.customer, 'amount': payment.amount, 'method': payment.method})
    return payment
