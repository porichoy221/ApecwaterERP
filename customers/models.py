"""Customers: one shared record per person for all branches (D-12).

What a customer owes (or has paid in advance) is NOT stored here. It is the
sum of their ledger lines per branch, in `sales.CustomerLedgerEntry`.
"""

import re

from django.core.exceptions import ValidationError
from django.db import models


def normalize_phone(phone):
    """Keep digits and a leading +, so '01711-000 000' and '01711000000' match."""
    phone = (phone or '').strip()
    plus = phone.startswith('+')
    digits = re.sub(r'\D', '', phone)
    return ('+' if plus else '') + digits


class Customer(models.Model):
    name = models.CharField(max_length=150)
    # One customer per phone number (owner, 2026-12-08). Stored normalised so
    # searching is reliable.
    phone = models.CharField(max_length=20, unique=True, help_text="Mobile number, e.g. 01711000000.")
    email = models.EmailField(blank=True, help_text="Optional.")
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, help_text="Untick instead of deleting.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f'{self.name} ({self.phone})'

    def clean(self):
        super().clean()
        self.phone = normalize_phone(self.phone)
        if len(self.phone.lstrip('+')) < 6:
            raise ValidationError({'phone': 'Enter a valid phone number.'})

    def save(self, *args, **kwargs):
        self.phone = normalize_phone(self.phone)
        super().save(*args, **kwargs)
