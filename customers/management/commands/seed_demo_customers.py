from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from customers.models import Customer

DEMO_CUSTOMERS = [
    ('Rahim Uddin', '01711000001', 'Mirpur, Dhaka'),
    ('Karima Begum', '01811000002', 'Agrabad, Chattogram'),
]


class Command(BaseCommand):
    help = "Create demo customers (development only)."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo_customers only runs when DJANGO_DEBUG=1 (development).")
        for name, phone, address in DEMO_CUSTOMERS:
            Customer.objects.get_or_create(phone=phone, defaults={'name': name, 'address': address})
        self.stdout.write(self.style.SUCCESS("Demo customers ready (search by phone 01711000001)."))
