"""`record()` is the only way to write the audit log."""

from decimal import Decimal

from .models import AuditLog


def _plain(value):
    """Make a value safe for JSON (Decimal, dates, model objects)."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def record(*, user, action, obj=None, branch=None, description='', reason='', details=None, ip_address=None):
    """Write one audit entry. Call it inside the action's transaction.
    `obj`: the record acted on. `branch`: taken from `obj.branch` if not given."""
    if branch is None and obj is not None:
        branch = getattr(obj, 'branch', None)
    return AuditLog.objects.create(
        user=user if getattr(user, 'pk', None) else None, branch=branch, action=action,
        object_type=obj._meta.model_name if obj is not None else '', object_id=str(obj.pk) if obj is not None else '',
        description=(description or (str(obj) if obj is not None else ''))[:255], reason=reason or '',
        details=_plain(details or {}), ip_address=ip_address)
