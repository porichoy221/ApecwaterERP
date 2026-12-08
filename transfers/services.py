"""Business actions for stock transfers. Views call these; nothing else
changes a transfer.

Each action checks permission again (role AND branch), runs in one
transaction, locks the transfer row so two people cannot decide the same
transfer at once, and moves stock only through `change_stock()`.
"""

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from audit.services import record as audit
from inventory import services as inventory_services
from inventory.models import StockMovement
from .models import StockTransfer, StockTransferItem, TransferStatusChange


class TransferError(Exception):
    """A transfer action that cannot be done. The message is shown to the user."""


def _check(user, branch, action):
    if not (user.can_transfer and user.can_work_at_branch(branch)):
        raise PermissionDenied(f'You are not allowed to {action} for {branch}.')


def _require_reason(reason):
    reason = (reason or '').strip()
    if not reason:
        raise TransferError('A reason is required.')
    return reason


def send_transfer(*, user, from_branch, to_branch, items, note=''):
    """Create a transfer and take the goods out of the sender's stock.
    `items` is a list of (product, quantity). Nothing is saved if any
    product does not have enough stock."""
    _check(user, from_branch, 'send stock')
    if from_branch == to_branch:
        raise TransferError('Choose a different receiving branch.')
    if not (from_branch.is_active and to_branch.is_active):
        raise TransferError('Both branches must be active.')
    if not items:
        raise TransferError('A transfer needs at least one item.')

    lines, seen = [], set()
    for product, quantity in items:
        if product.pk in seen:
            raise TransferError(f'{product.code} is listed twice. Put it on one line.')
        seen.add(product.pk)
        quantity = inventory_services.clean_quantity(product, quantity)
        if quantity <= 0:
            raise TransferError(f'Quantity of {product.code} must be more than zero.')
        lines.append((product, quantity))

    with transaction.atomic():
        transfer = StockTransfer.objects.create(
            from_branch=from_branch, to_branch=to_branch, note=note.strip(), created_by=user)
        for product, quantity in sorted(lines, key=lambda line: line[0].pk):
            StockTransferItem.objects.create(transfer=transfer, product=product, quantity=quantity)
            # Raises InsufficientStock (and rolls everything back) if short.
            inventory_services.change_stock(
                branch=from_branch, product=product, change=-quantity,
                movement_type=StockMovement.Type.TRANSFER_OUT, user=user,
                reason=f'Transfer #{transfer.pk} to {to_branch}')
        _history(transfer, user, '', StockTransfer.Status.PENDING)
        audit(user=user, action='transfer.sent', obj=transfer, branch=from_branch,
              details={'to': to_branch, 'items': [(p.code, q) for p, q in lines]})
    return transfer


def _lock_pending(transfer):
    transfer = StockTransfer.objects.select_for_update().get(pk=transfer.pk)
    if not transfer.is_pending:
        raise TransferError(f'Transfer #{transfer.pk} is already {transfer.get_status_display().lower()}.')
    return transfer


def _history(transfer, user, from_status, to_status, reason=''):
    TransferStatusChange.objects.create(transfer=transfer, from_status=from_status, to_status=to_status,
                                        changed_by=user, reason=reason)


def _finish(transfer, user, status, reason=''):
    _history(transfer, user, transfer.status, status, reason)
    audit(user=user, action=f'transfer.{status}', obj=transfer,
          branch=transfer.from_branch if status == StockTransfer.Status.CANCELLED else transfer.to_branch,
          reason=reason)
    transfer.status = status
    transfer.decided_by = user
    transfer.decided_at = timezone.now()
    transfer.decision_reason = reason
    transfer.save(update_fields=['status', 'decided_by', 'decided_at', 'decision_reason'])


def _return_to_sender(transfer, user, why):
    for item in transfer.items.select_related('product').order_by('product_id'):
        inventory_services.change_stock(
            branch=transfer.from_branch, product=item.product, change=item.quantity,
            movement_type=StockMovement.Type.TRANSFER_RETURN, user=user,
            reason=f'Transfer #{transfer.pk} {why}')


def receive_transfer(*, user, transfer):
    """The receiving branch confirms: only now does the stock become
    available there."""
    _check(user, transfer.to_branch, 'receive stock')
    with transaction.atomic():
        transfer = _lock_pending(transfer)
        for item in transfer.items.select_related('product').order_by('product_id'):
            inventory_services.change_stock(
                branch=transfer.to_branch, product=item.product, change=item.quantity,
                movement_type=StockMovement.Type.TRANSFER_IN, user=user,
                reason=f'Transfer #{transfer.pk} from {transfer.from_branch}')
        _finish(transfer, user, StockTransfer.Status.RECEIVED)
    return transfer


def reject_transfer(*, user, transfer, reason):
    """The receiving branch refuses the goods: they go back to the sender."""
    _check(user, transfer.to_branch, 'reject stock')
    reason = _require_reason(reason)
    with transaction.atomic():
        transfer = _lock_pending(transfer)
        _return_to_sender(transfer, user, f'rejected by {transfer.to_branch}: {reason}')
        _finish(transfer, user, StockTransfer.Status.REJECTED, reason)
    return transfer


def cancel_transfer(*, user, transfer, reason):
    """The sending branch takes the transfer back before it is received."""
    _check(user, transfer.from_branch, 'cancel transfers')
    reason = _require_reason(reason)
    with transaction.atomic():
        transfer = _lock_pending(transfer)
        _return_to_sender(transfer, user, f'cancelled by sender: {reason}')
        _finish(transfer, user, StockTransfer.Status.CANCELLED, reason)
    return transfer


# --- Changing the status later (owner request 2026-12-08, D-33) ----------------

DECIDED = (StockTransfer.Status.RECEIVED, StockTransfer.Status.REJECTED, StockTransfer.Status.CANCELLED)


def _branch_giving_back(transfer):
    """Where the goods are now: the receiver after "received", otherwise
    (rejected or cancelled) the sender."""
    if transfer.status == StockTransfer.Status.RECEIVED:
        return transfer.to_branch
    return transfer.from_branch


def reopen_transfer(*, user, transfer, reason):
    """Put a received, rejected or cancelled transfer back "in transit".

    A correction, so only an Owner or a Manager of the branch that holds the
    goods now, with a reason (CLAUDE.md rule 4). The goods leave that
    branch's stock again (refused if they are no longer there, e.g. sold).
    """
    reason = _require_reason(reason)
    with transaction.atomic():
        transfer = StockTransfer.objects.select_for_update().get(pk=transfer.pk)
        if transfer.status not in DECIDED:
            raise TransferError(f'Transfer #{transfer.pk} is already in transit.')
        holder = _branch_giving_back(transfer)
        if not (user.can_reverse and user.can_work_at_branch(holder)):
            raise PermissionDenied(f'Only the Owner or a Manager of {holder} can change this transfer back.')
        old = transfer.status
        for item in transfer.items.select_related('product').order_by('product_id'):
            # Raises InsufficientStock (and rolls everything back) if the goods are gone.
            inventory_services.change_stock(
                branch=holder, product=item.product, change=-item.quantity,
                movement_type=StockMovement.Type.TRANSFER_OUT, user=user,
                reason=f'Transfer #{transfer.pk} put back in transit (was {old}): {reason}')
        _history(transfer, user, old, StockTransfer.Status.PENDING, reason)
        audit(user=user, action='transfer.reopened', obj=transfer, branch=holder, reason=reason,
              details={'was': old})
        transfer.status = StockTransfer.Status.PENDING
        transfer.decided_by = None
        transfer.decided_at = None
        transfer.decision_reason = ''
        transfer.save(update_fields=['status', 'decided_by', 'decided_at', 'decision_reason'])
    return transfer


def allowed_statuses(user, transfer):
    """The statuses this user may change the transfer to (for the form)."""
    Status = StockTransfer.Status
    can_to = user.can_transfer and user.can_work_at_branch(transfer.to_branch)
    can_from = user.can_transfer and user.can_work_at_branch(transfer.from_branch)
    if transfer.is_pending:
        return [s for s, ok in ((Status.RECEIVED, can_to), (Status.REJECTED, can_to), (Status.CANCELLED, can_from))
                if ok]
    holder = _branch_giving_back(transfer)
    if not (user.can_reverse and user.can_work_at_branch(holder)):
        return []
    options = [Status.PENDING]
    options += [s for s, ok in ((Status.RECEIVED, can_to), (Status.REJECTED, can_to), (Status.CANCELLED, can_from))
                if ok and s != transfer.status]
    return options


def change_transfer_status(*, user, transfer, status, reason=''):
    """One entry point for the "Change status" page. From in transit this is
    receive / reject / cancel. From a decided status the transfer is first
    put back in transit (correction, Owner/Manager, reason) and then, if
    another status was chosen, decided again; all in one transaction."""
    Status = StockTransfer.Status
    with transaction.atomic():
        # Read the current status under a lock: the page may show an old one.
        transfer = StockTransfer.objects.select_for_update().select_related(
            'from_branch', 'to_branch').get(pk=transfer.pk)
        if status not in allowed_statuses(user, transfer):
            raise PermissionDenied('You may not change this transfer to that status.')
        if transfer.status in DECIDED:
            transfer = reopen_transfer(user=user, transfer=transfer, reason=reason)
        if status == Status.RECEIVED:
            transfer = receive_transfer(user=user, transfer=transfer)
        elif status == Status.REJECTED:
            transfer = reject_transfer(user=user, transfer=transfer, reason=reason)
        elif status == Status.CANCELLED:
            transfer = cancel_transfer(user=user, transfer=transfer, reason=reason)
    return transfer
