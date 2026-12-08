from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models


class User(AbstractUser):
    """Login account. Extends Django's user with a role and a branch."""

    class Role(models.TextChoices):
        OWNER = 'owner', 'Owner / Admin'
        MANAGER = 'manager', 'Branch manager'
        ACCOUNTANT = 'accountant', 'Accountant'
        SALESMAN = 'salesman', 'Salesman'

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.SALESMAN)
    branch = models.ForeignKey(
        'branches.Branch', null=True, blank=True,
        on_delete=models.PROTECT, related_name='users',
        help_text="Leave empty only for the Owner (who can see every branch).",
    )

    def clean(self):
        super().clean()
        if self.role != self.Role.OWNER and self.branch_id is None:
            raise ValidationError({'branch': 'Every user except the Owner must belong to a branch.'})

    @property
    def is_owner(self):
        return self.role == self.Role.OWNER

    @property
    def can_see_all_branches(self):
        return self.is_owner
