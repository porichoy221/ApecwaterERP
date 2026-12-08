from django.db import models


class PaymentMethod(models.TextChoices):
    """Ways money is paid (REQUIREMENTS.md PA-01). Used by supplier payments
    (purchasing) and customer payments (sales)."""

    CASH = 'cash', 'Cash'
    BKASH = 'bkash', 'bKash'
    NAGAD = 'nagad', 'Nagad'
    ROCKET = 'rocket', 'Rocket'
    BANK = 'bank', 'Bank'
    CARD = 'card', 'Card'
