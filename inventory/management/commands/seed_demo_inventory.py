from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from branches.models import Branch
from inventory import services
from inventory.models import Category, Product, StockMovement

DEMO_PRODUCTS = [
    # code, name, category, model, unit, buying, selling, minimum
    ('RO-75', 'RO purifier 75 GPD', 'RO purifiers', 'ROES-PH75', 'pcs', '12500.00', '16500.00', '15000.00'),
    ('RO-50', 'RO purifier 50 GPD', 'RO purifiers', 'ROES-50', 'pcs', '9800.00', '13000.00', '11800.00'),
    ('F-SED', 'Sediment filter 10"', 'Filters', '', 'pcs', '150.00', '250.00', '200.00'),
    ('F-CTO', 'Carbon block filter 10"', 'Filters', '', 'pcs', '220.00', '350.00', '300.00'),
    ('M-75', 'RO membrane 75 GPD', 'Spare parts', 'MEM-75', 'pcs', '1400.00', '2200.00', '1900.00'),
    ('P-QTR', '1/4" water pipe', 'Pipes', '', 'm', '12.00', '20.00', '16.00'),
]
DEMO_OPENING = {'HB': 100, 'SB1': 40, 'SB2': 20}


class Command(BaseCommand):
    help = "Create demo categories, products and opening stock (development only). Run seed_demo first."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo_inventory only runs when DJANGO_DEBUG=1 (development).")
        owner = User.objects.filter(role=User.Role.OWNER).first()
        if owner is None:
            raise CommandError("No Owner user found. Run `python manage.py seed_demo` first.")

        for code, name, category_name, model, unit, buying, selling, minimum in DEMO_PRODUCTS:
            category, _ = Category.objects.get_or_create(name=category_name)
            product, _ = Product.objects.get_or_create(code=code, defaults={
                'name': name, 'category': category, 'model_name': model, 'unit': unit,
                'buying_price': Decimal(buying), 'selling_price': Decimal(selling),
                'min_price': Decimal(minimum)})
            for branch in Branch.objects.filter(code__in=DEMO_OPENING):
                already = StockMovement.objects.filter(
                    branch=branch, product=product, movement_type=StockMovement.Type.OPENING).exists()
                if not already:
                    # Through the service, like a real user would.
                    services.enter_opening_stock(user=owner, branch=branch, product=product,
                                                 quantity=DEMO_OPENING[branch.code], note='Demo data')
        self.stdout.write(self.style.SUCCESS("Demo products and opening stock ready."))
