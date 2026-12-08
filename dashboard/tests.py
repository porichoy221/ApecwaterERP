from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from branches.models import Branch


class DashboardTests(TestCase):
    def setUp(self):
        self.hb = Branch.objects.create(name='Head', code='HB', is_head=True)
        self.sb1 = Branch.objects.create(name='Sub 1', code='SB1')

    def test_dashboard_requires_login(self):
        r = self.client.get(reverse('dashboard'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_owner_sees_branch_count(self):
        owner = User.objects.create_user('owner', password='x', role=User.Role.OWNER)
        self.client.force_login(owner)
        self.assertEqual(self.client.get(reverse('dashboard')).context['branch_count'], 2)

    def test_salesman_does_not_see_branch_count(self):
        sales = User.objects.create_user('s', password='x', role=User.Role.SALESMAN, branch=self.sb1)
        self.client.force_login(sales)
        r = self.client.get(reverse('dashboard'))
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.context['branch_count'])
