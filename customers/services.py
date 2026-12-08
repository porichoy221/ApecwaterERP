"""Customer actions that other modules use (owner request 2026-12-08, D-31).

A sale can name a customer who is not in the database yet: the sale page
sends phone, name and (optional) email, and the customer is added in the
same transaction as the sale, so a failed sale adds no customer.
"""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from accounts.models import User
from audit.services import record as audit

from .models import Customer, normalize_phone


def find_customer(phone):
    """The customer with this phone (any spelling of it), or None."""
    phone = normalize_phone(phone)
    return Customer.objects.filter(phone=phone).first() if phone else None


@transaction.atomic
def find_or_create_customer(*, user, phone, name='', email=''):
    """Return (customer, created).

    An existing phone number gives the existing customer; the name and email
    typed are not used to change it (edit the customer for that). A new
    phone number needs a name and adds the customer.
    """
    if user.role not in User.PAYMENT_ROLES:
        raise PermissionDenied('You may not add customers.')
    existing = find_customer(phone)
    if existing is not None:
        return existing, False
    name = (name or '').strip()
    if not name:
        raise ValidationError({'customer_name': 'This phone is not in the customer list. Type the name to add the customer.'})
    customer = Customer(name=name, phone=phone, email=(email or '').strip())
    customer.full_clean()
    customer.save()
    audit(user=user, action='customer.create', obj=customer, description=str(customer),
          details={'email': customer.email, 'source': 'sale'})
    return customer, True
