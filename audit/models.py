"""The audit log (Stage 10, docs/security/AUDIT_LOGGING.md): who did what,
when, where and why. Append-only. Written only through
`audit.services.record()`, inside the same transaction as the action, so an
action cannot be saved without its entry (and a failed one leaves none)."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class AuditQuerySet(models.QuerySet):
    def visible_to(self, user):
        """Owner: everything. Manager: entries of their branches."""
        if user.can_see_all_branches:
            return self
        return self.filter(branch_id__in=user.visible_branch_ids())

    def update(self, **kwargs):
        raise ValidationError('Audit entries cannot be changed.')

    def delete(self):
        raise ValidationError('Audit entries cannot be deleted.')


class AuditLog(models.Model):
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                             related_name='audit_entries', help_text="Empty only for a failed login.")
    branch = models.ForeignKey('branches.Branch', null=True, blank=True, on_delete=models.PROTECT,
                               related_name='audit_entries')
    action = models.CharField(max_length=40, db_index=True, help_text="e.g. sale.created, sale.reversed")
    object_type = models.CharField(max_length=40, blank=True)
    object_id = models.CharField(max_length=40, blank=True)
    description = models.CharField(max_length=255, blank=True)
    reason = models.TextField(blank=True)
    details = models.JSONField(default=dict, blank=True, help_text="Changed values. Never passwords.")
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    objects = AuditQuerySet.as_manager()

    class Meta:
        ordering = ['-timestamp', '-pk']

    def __str__(self):
        return f'{self.timestamp:%Y-%m-%d %H:%M} {self.user} {self.action}'

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError('Audit entries cannot be changed.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError('Audit entries cannot be deleted.')
