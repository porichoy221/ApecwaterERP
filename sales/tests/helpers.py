from decimal import Decimal as D

from customers.models import Customer
from inventory import services as inventory_services
from inventory.tests.helpers import make_world


def make_shop(test):
    """make_world + stock at both branches + a customer."""
    make_world(test)
    for branch in (test.hb, test.sb1):
        inventory_services.enter_opening_stock(user=test.owner, branch=branch, product=test.product, quantity=100)
        inventory_services.enter_opening_stock(user=test.owner, branch=branch, product=test.pipe, quantity=500)
    test.customer = Customer.objects.create(name='Rahim', phone='01711000000')
    # product: selling 250, minimum 200. pipe: selling 20/m, minimum 16/m.
    test.D = D
