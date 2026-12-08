from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from .models import Branch


class BranchRulesTests(TestCase):
    def test_only_one_head_branch_allowed(self):
        Branch.objects.create(name='Head', code='HB', is_head=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Branch.objects.create(name='Second head', code='H2', is_head=True)

    def test_many_sub_branches_allowed(self):
        Branch.objects.create(name='Head', code='HB', is_head=True)
        for i in range(3):
            Branch.objects.create(name=f'Sub {i}', code=f'SB{i}')
        self.assertEqual(Branch.objects.count(), 4)


class AccessTests(TestCase):
    def setUp(self):
        self.hb = Branch.objects.create(name='Head', code='HB', is_head=True)
        self.sb1 = Branch.objects.create(name='Sub 1', code='SB1')
        self.owner = User.objects.create_user('owner', password='x', role=User.Role.OWNER)
        self.mgr = User.objects.create_user('mgr', password='x', role=User.Role.MANAGER, branch=self.sb1)
        self.sales = User.objects.create_user('sales', password='x', role=User.Role.SALESMAN, branch=self.sb1)

    def test_owner_sees_all_branches(self):
        self.client.force_login(self.owner)
        r = self.client.get(reverse('branch_list'))
        self.assertEqual(len(r.context['branches']), 2)

    def test_manager_sees_only_own_branch(self):
        self.client.force_login(self.mgr)
        r = self.client.get(reverse('branch_list'))
        self.assertEqual([b.code for b in r.context['branches']], ['SB1'])

    def test_anonymous_is_sent_to_login(self):
        r = self.client.get(reverse('branch_list'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_menu_shows_branches_link_only_to_allowed_roles(self):
        self.client.force_login(self.mgr)
        self.assertContains(self.client.get(reverse('dashboard')), reverse('branch_list'))
        self.client.force_login(self.sales)
        self.assertNotContains(self.client.get(reverse('dashboard')), reverse('branch_list'))

    def test_salesman_cannot_open_branch_list(self):
        self.client.force_login(self.sales)
        self.assertEqual(self.client.get(reverse('branch_list')).status_code, 403)

    def test_login_works(self):
        r = self.client.post(reverse('login'), {'username': 'owner', 'password': 'x'})
        self.assertRedirects(r, reverse('dashboard'))


class ManagerSeveralBranchesTests(TestCase):
    """A Manager can look after extra branches (DECISIONS.md D-16)."""

    def setUp(self):
        self.hb = Branch.objects.create(name='Head', code='HB', is_head=True)
        self.sb1 = Branch.objects.create(name='Sub 1', code='SB1')
        self.sb2 = Branch.objects.create(name='Sub 2', code='SB2')

    def codes_seen_by(self, user):
        return sorted(b.code for b in Branch.objects.visible_to(user))

    def test_manager_sees_main_and_extra_branches(self):
        mgr = User.objects.create_user('m', password='x', role=User.Role.MANAGER, branch=self.sb1)
        mgr.extra_branches.add(self.sb2)
        self.assertEqual(self.codes_seen_by(mgr), ['SB1', 'SB2'])

    def test_manager_without_extra_branches_sees_only_main(self):
        mgr = User.objects.create_user('m', password='x', role=User.Role.MANAGER, branch=self.sb1)
        self.assertEqual(self.codes_seen_by(mgr), ['SB1'])

    def test_extra_branches_are_ignored_for_other_roles(self):
        sales = User.objects.create_user('s', password='x', role=User.Role.SALESMAN, branch=self.sb1)
        sales.extra_branches.add(self.sb2)  # wrong data: must not widen access
        self.assertEqual(self.codes_seen_by(sales), ['SB1'])

    def test_branch_list_page_shows_manager_all_their_branches(self):
        mgr = User.objects.create_user('m', password='x', role=User.Role.MANAGER, branch=self.sb1)
        mgr.extra_branches.add(self.hb)
        self.client.force_login(mgr)
        r = self.client.get(reverse('branch_list'))
        self.assertEqual(sorted(b.code for b in r.context['branches']), ['HB', 'SB1'])
