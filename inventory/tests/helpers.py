from decimal import Decimal

from accounts.models import User
from branches.models import Branch
from inventory.models import Category, Product


def make_world(test):
    """Two branches, one product, and a user of every role. Attached to `test`."""
    test.hb = Branch.objects.create(name='Head', code='HB', is_head=True)
    test.sb1 = Branch.objects.create(name='Sub 1', code='SB1')
    test.category = Category.objects.create(name='Filters')
    test.product = Product.objects.create(
        code='F-01', name='Sediment filter', category=test.category,
        buying_price=Decimal('150.00'), selling_price=Decimal('250.00'),
        min_price=Decimal('200.00'))
    test.pipe = Product.objects.create(
        code='P-01', name='Water pipe', category=test.category, unit=Product.Unit.METRE,
        buying_price=Decimal('12.00'), selling_price=Decimal('20.00'), min_price=Decimal('16.00'))
    test.owner = User.objects.create_user('owner', password='x', role=User.Role.OWNER)
    test.mgr_hb = User.objects.create_user('mgr', password='x', role=User.Role.MANAGER, branch=test.hb)
    test.acc_hb = User.objects.create_user('acc', password='x', role=User.Role.ACCOUNTANT, branch=test.hb)
    test.sales_hb = User.objects.create_user('sales', password='x', role=User.Role.SALESMAN, branch=test.hb)
    test.sales_sb1 = User.objects.create_user('sales1', password='x', role=User.Role.SALESMAN, branch=test.sb1)
