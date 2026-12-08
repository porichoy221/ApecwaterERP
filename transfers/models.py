"""Stock transfers between branches (BUSINESS_RULES.md section 3).

A transfer is NOT a sale: no money, no customer, no receipt.

    pending  --receiver confirms-->  received
    pending  --receiver rejects-->   rejected   (goods go back to the sender)
    pending  --sender cancels-->     cancelled  (goods go back to the sender)

The sender's stock goes down when the transfer is created. Until the
receiver confirms, the goods are "in transit": counted at neither branch,
so they cannot be sold twice. In-transit quantities are simply the items of
pending transfers (no extra stock table; design point C-7).

Only `transfers.services` changes a transfer. Stock moves through
`inventory.services.change_stock()`.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q


class StockTransferQuerySet(models.QuerySet):
    def visible_to(self, user):
        """Transfers sent from OR to one of the user's branches."""
        if user.can_see_all_branches:
            return self
        ids = user.visible_branch_ids()
        return self.filter(Q(from_branch_id__in=ids) | Q(to_branch_id__in=ids))


class StockTransfer(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'In transit'
        RECEIVED = 'received', 'Received'
        REJECTED = 'rejected', 'Rejected'
        CANCELLED = 'cancelled', 'Cancelled'

    from_branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, related_name='transfers_out')
    to_branch = models.ForeignKey('branches.Branch', on_delete=models.PROTECT, related_name='transfers_in')
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name='transfers_sent')
    created_at = models.DateTimeField(auto_now_add=True)
    # Filled once, when the transfer leaves "pending".
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                   related_name='transfers_decided')
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_reason = models.TextField(blank=True)

    objects = StockTransferQuerySet.as_manager()

    class Meta:
        ordering = ['-created_at', '-pk']
        constraints = [
            models.CheckConstraint(condition=~Q(from_branch=models.F('to_branch')),
                                   name='transfer_between_different_branches'),
            # Pending = not decided yet; any other status = decided by someone.
            models.CheckConstraint(
                condition=(Q(status='pending', decided_by__isnull=True, decided_at__isnull=True)
                           | (~Q(status='pending') & Q(decided_by__isnull=False, decided_at__isnull=False))),
                name='transfer_decision_matches_status',
            ),
            # Rejecting or cancelling must say why.
            models.CheckConstraint(
                condition=~Q(status__in=['rejected', 'cancelled']) | ~Q(decision_reason=''),
                name='transfer_reject_cancel_needs_reason',
            ),
        ]

    def __str__(self):
        return f'Transfer #{self.pk}: {self.from_branch} -> {self.to_branch}'

    @property
    def is_pending(self):
        return self.status == self.Status.PENDING


class StockTransferItem(models.Model):
    transfer = models.ForeignKey(StockTransfer, on_delete=models.PROTECT, related_name='items')
    product = models.ForeignKey('inventory.Product', on_delete=models.PROTECT, related_name='transfer_items')
    quantity = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ['pk']
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name='transfer_item_quantity_positive'),
            models.UniqueConstraint(fields=['transfer', 'product'], name='one_line_per_product_per_transfer'),
        ]

    def __str__(self):
        return f'{self.quantity} x {self.product.code}'
