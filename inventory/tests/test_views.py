"""Pages: who may open them, and that each branch sees only its own stock."""

from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from inventory import services
from inventory.models import Product, Stock, StockMovement
from .helpers import make_world


class PagePermissionTests(TestCase):
    def setUp(self):
        make_world(self)

    def status(self, user, name, **kwargs):
        self.client.force_login(user)
        return self.client.get(reverse(name, kwargs=kwargs)).status_code

    def test_every_role_can_view_products_stock_and_history(self):
        for user in (self.owner, self.mgr_hb, self.acc_hb, self.sales_hb):
            for name in ('inventory_products', 'inventory_stock', 'inventory_movements'):
                self.assertEqual(self.status(user, name), 200, (user.role, name))

    def test_only_owner_and_manager_can_edit_catalogue_and_change_stock(self):
        pages = [('inventory_product_create', {}), ('inventory_product_edit', {'pk': self.product.pk}),
                 ('inventory_categories', {}), ('inventory_category_create', {}),
                 ('inventory_opening', {}), ('inventory_adjust', {})]
        for name, kwargs in pages:
            for user in (self.owner, self.mgr_hb):
                self.assertEqual(self.status(user, name, **kwargs), 200, (user.role, name))
            for user in (self.acc_hb, self.sales_hb):
                self.assertEqual(self.status(user, name, **kwargs), 403, (user.role, name))

    def test_anonymous_is_sent_to_login(self):
        r = self.client.get(reverse('inventory_stock'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])


class BranchIsolationTests(TestCase):
    def setUp(self):
        make_world(self)
        services.enter_opening_stock(user=self.owner, branch=self.hb, product=self.product, quantity=5)
        services.enter_opening_stock(user=self.owner, branch=self.sb1, product=self.product, quantity=9)

    def branches_in(self, user, name, query=''):
        self.client.force_login(user)
        r = self.client.get(reverse(name) + query)
        key = 'rows' if name == 'inventory_stock' else 'movements'
        return sorted({row.branch.code for row in r.context[key]})

    def test_owner_sees_all_branches(self):
        self.assertEqual(self.branches_in(self.owner, 'inventory_stock'), ['HB', 'SB1'])
        self.assertEqual(self.branches_in(self.owner, 'inventory_movements'), ['HB', 'SB1'])

    def test_salesman_sees_only_own_branch(self):
        self.assertEqual(self.branches_in(self.sales_sb1, 'inventory_stock'), ['SB1'])
        self.assertEqual(self.branches_in(self.sales_sb1, 'inventory_movements'), ['SB1'])

    def test_branch_filter_cannot_reach_another_branch(self):
        # Asking for HB in the URL must not show HB's stock to a SB1 salesman.
        query = f'?branch={self.hb.pk}'
        self.assertEqual(self.branches_in(self.sales_sb1, 'inventory_stock', query), ['SB1'])

    def test_manager_with_extra_branch_sees_both(self):
        self.mgr_hb.extra_branches.add(self.sb1)
        self.assertEqual(self.branches_in(self.mgr_hb, 'inventory_stock'), ['HB', 'SB1'])

    def test_manager_sees_only_own_branch_without_extras(self):
        self.assertEqual(self.branches_in(self.mgr_hb, 'inventory_stock'), ['HB'])


class StockFormTests(TestCase):
    def setUp(self):
        make_world(self)

    def test_adjust_form_removes_stock_with_reason(self):
        services.enter_opening_stock(user=self.owner, branch=self.hb, product=self.product, quantity=5)
        self.client.force_login(self.mgr_hb)
        r = self.client.post(reverse('inventory_adjust'), {
            'branch': self.hb.pk, 'product': self.product.pk,
            'direction': 'remove', 'quantity': 2, 'reason': 'Broken housing'})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Stock.objects.get(branch=self.hb, product=self.product).quantity, 3)

    def test_adjust_form_shows_error_when_stock_too_low(self):
        self.client.force_login(self.mgr_hb)
        r = self.client.post(reverse('inventory_adjust'), {
            'branch': self.hb.pk, 'product': self.product.pk,
            'direction': 'remove', 'quantity': 1, 'reason': 'x'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Not enough stock')
        self.assertFalse(StockMovement.objects.exists())

    def test_manager_cannot_post_to_branch_outside_their_list(self):
        self.client.force_login(self.mgr_hb)
        r = self.client.post(reverse('inventory_opening'), {
            'branch': self.sb1.pk, 'product': self.product.pk, 'quantity': 3})
        self.assertEqual(r.status_code, 200)  # form error: SB1 is not a valid choice
        self.assertFalse(StockMovement.objects.exists())

    def test_opening_form_twice_shows_friendly_error(self):
        self.client.force_login(self.owner)
        data = {'branch': self.hb.pk, 'product': self.product.pk, 'quantity': 3}
        self.client.post(reverse('inventory_opening'), data)
        r = self.client.post(reverse('inventory_opening'), data)
        self.assertContains(r, 'already entered')
        self.assertEqual(Stock.objects.get(branch=self.hb, product=self.product).quantity, 3)

    def test_manager_creates_product_with_decimal_prices(self):
        self.client.force_login(self.mgr_hb)
        r = self.client.post(reverse('inventory_product_create'), {
            'code': 'RO-75', 'name': 'RO purifier 75G', 'category': self.category.pk,
            'model_name': 'ROES-PH75', 'unit': 'pcs', 'buying_price': '12500.50',
            'selling_price': '16999.99', 'min_price': '15500.00', 'is_active': 'on'})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(str(Product.objects.get(code='RO-75').selling_price), '16999.99')

    def test_salesman_and_accountant_see_buying_selling_and_minimum_price(self):
        for user in (self.sales_hb, self.acc_hb):
            self.client.force_login(user)
            r = self.client.get(reverse('inventory_products'))
            for price in ('150.00', '250.00', '200.00'):
                self.assertContains(r, price)

    def test_product_form_requires_minimum_price_not_above_selling(self):
        self.client.force_login(self.owner)
        data = {'code': 'X-1', 'name': 'X', 'category': self.category.pk, 'unit': 'pcs',
                'buying_price': '10.00', 'selling_price': '20.00', 'is_active': 'on'}
        r = self.client.post(reverse('inventory_product_create'), data)
        self.assertEqual(r.status_code, 200)  # min_price missing
        r = self.client.post(reverse('inventory_product_create'), {**data, 'min_price': '25.00'})
        self.assertContains(r, 'cannot be higher than the selling price')
        r = self.client.post(reverse('inventory_product_create'), {**data, 'min_price': '18.00'})
        self.assertEqual(r.status_code, 302)

    def test_adjust_form_accepts_decimal_metres_for_pipe(self):
        services.enter_opening_stock(user=self.owner, branch=self.hb, product=self.pipe, quantity=50)
        self.client.force_login(self.mgr_hb)
        r = self.client.post(reverse('inventory_adjust'), {
            'branch': self.hb.pk, 'product': self.pipe.pk,
            'direction': 'remove', 'quantity': '2.5', 'reason': 'Cut for display'})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Stock.objects.get(branch=self.hb, product=self.pipe).quantity, Decimal('47.50'))

    def test_adjust_form_refuses_half_a_piece(self):
        services.enter_opening_stock(user=self.owner, branch=self.hb, product=self.product, quantity=5)
        self.client.force_login(self.mgr_hb)
        r = self.client.post(reverse('inventory_adjust'), {
            'branch': self.hb.pk, 'product': self.product.pk,
            'direction': 'remove', 'quantity': '0.5', 'reason': 'x'})
        self.assertContains(r, 'not a whole number')
