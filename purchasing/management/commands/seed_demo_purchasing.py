from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from purchasing.models import Supplier

DEMO_SUPPLIERS = [
    ('Aqua Parts Ltd', '01700-000001', 'Dhaka'),
    ('Pure Flow Traders', '01800-000002', 'Chattogram'),
]


class Command(BaseCommand):
    help = "Create demo suppliers (development only)."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo_purchasing only runs when DJANGO_DEBUG=1 (development).")
        for name, phone, address in DEMO_SUPPLIERS:
            Supplier.objects.get_or_create(name=name, defaults={'phone': phone, 'address': address})
        self.stdout.write(self.style.SUCCESS("Demo suppliers ready. Enter purchases on the Purchases page."))
