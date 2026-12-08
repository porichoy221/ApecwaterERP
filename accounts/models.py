from django.contrib.auth.models import AbstractUser, UserManager
from django.core.exceptions import ValidationError
from django.db import models


class AppUserManager(UserManager):
    """Django's normal user manager, with one safety change.

    `python manage.py createsuperuser` calls `create_superuser()`. Django's
    version would give the new user the default role (Salesman) and no branch,
    so the person who owns the system would get "403 Forbidden" on Owner pages.
    Here a superuser is always created as an Owner.
    """

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault('role', User.Role.OWNER)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    """Login account. Extends Django's user with a role and a branch."""

    class Role(models.TextChoices):
        OWNER = 'owner', 'Owner / Admin'
        MANAGER = 'manager', 'Branch manager'
        ACCOUNTANT = 'accountant', 'Accountant'
        SALESMAN = 'salesman', 'Salesman'

    # Role groups used by more than one place (a page and the menu), defined
    # once so they can never disagree. Pages list them in `allowed_roles`.
    BRANCH_LIST_ROLES = (Role.OWNER, Role.MANAGER)
    # Stage 2 (inventory). Everyone may VIEW products and their own branches'
    # stock; these groups may CHANGE things. See docs/security/PERMISSIONS.md.
    CATALOGUE_EDIT_ROLES = (Role.OWNER, Role.MANAGER)   # categories, products, prices
    STOCK_CHANGE_ROLES = (Role.OWNER, Role.MANAGER)     # opening stock, adjustments
    # Stage 3 (purchasing): suppliers, purchases and supplier payments.
    PURCHASE_ROLES = (Role.OWNER, Role.MANAGER, Role.ACCOUNTANT)
    # Corrections of saved financial records (CLAUDE.md rule 4).
    REVERSAL_ROLES = (Role.OWNER, Role.MANAGER)
    # Stage 4 (owner, 2026-12-08): send, receive, reject and cancel stock
    # transfers, at their own branches (Owner: any). Accountants only VIEW.
    TRANSFER_ROLES = (Role.OWNER, Role.MANAGER, Role.SALESMAN)
    # Stage 5: who may make sales, and who may receive customer payments and
    # add customers (PERMISSIONS.md matrix). Everyone may VIEW their
    # branches' sales and customers.
    SALES_ROLES = (Role.OWNER, Role.MANAGER, Role.SALESMAN)
    PAYMENT_ROLES = (Role.OWNER, Role.MANAGER, Role.ACCOUNTANT, Role.SALESMAN)
    # Stage 8 (owner, 2026-12-08): expenses and employees (no approval
    # needed); daily cash closing also by salesmen. Reversing an expense:
    # REVERSAL_ROLES.
    EXPENSE_ROLES = (Role.OWNER, Role.MANAGER, Role.ACCOUNTANT)
    CLOSING_ROLES = (Role.OWNER, Role.MANAGER, Role.ACCOUNTANT, Role.SALESMAN)

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.SALESMAN)
    branch = models.ForeignKey(
        'branches.Branch', null=True, blank=True,
        on_delete=models.PROTECT, related_name='users',
        help_text="Main branch. Leave empty only for the Owner (who can see every branch).",
    )
    # Managers can be given more branches (decision D-16). Other roles work
    # at their main branch only, so this list is ignored for them.
    extra_branches = models.ManyToManyField(
        'branches.Branch', blank=True, related_name='extra_managers',
        help_text="Managers only: other branches this manager also looks after.",
    )

    objects = AppUserManager()

    class Meta(AbstractUser.Meta):
        constraints = [
            # Database-level rule: every user except the Owner belongs to a
            # branch. `clean()` below gives a friendly message in forms, but
            # code that calls `create_user()` skips `clean()`; this constraint
            # cannot be skipped.
            models.CheckConstraint(
                condition=models.Q(role='owner') | models.Q(branch__isnull=False),
                name='non_owner_must_have_branch',
            ),
        ]

    def clean(self):
        super().clean()
        if self.role != self.Role.OWNER and self.branch_id is None:
            raise ValidationError({'branch': 'Every user except the Owner must belong to a branch.'})

    @property
    def is_owner(self):
        return self.role == self.Role.OWNER

    @property
    def can_see_all_branches(self):
        return self.is_owner

    def visible_branch_ids(self):
        """IDs of the branches this user may see (not used for the Owner).

        Everyone sees their main branch. A Manager also sees `extra_branches`.
        Every branch filter in the system goes through this one method.
        """
        ids = {self.branch_id} if self.branch_id else set()
        if self.role == self.Role.MANAGER:
            ids.update(self.extra_branches.values_list('pk', flat=True))
        return ids

    def can_work_at_branch(self, branch):
        """True if this user may see `branch` (all branches for the Owner)."""
        return self.can_see_all_branches or branch.pk in self.visible_branch_ids()

    @property
    def can_edit_catalogue(self):
        """Used by the menu and pages: may add/edit categories and products."""
        return self.role in self.CATALOGUE_EDIT_ROLES

    @property
    def can_change_stock(self):
        """Used by the menu and pages: may enter opening stock and adjustments
        (only at branches they can see; the service checks that too)."""
        return self.role in self.STOCK_CHANGE_ROLES

    @property
    def can_purchase(self):
        """Used by the menu and pages: may see suppliers and enter purchases
        and supplier payments (at branches they can see)."""
        return self.role in self.PURCHASE_ROLES

    @property
    def can_reverse(self):
        """May reverse (cancel with a reason) a saved purchase or payment."""
        return self.role in self.REVERSAL_ROLES

    @property
    def can_transfer(self):
        """Used by the menu and pages: may send and decide stock transfers."""
        return self.role in self.TRANSFER_ROLES

    @property
    def can_sell(self):
        return self.role in self.SALES_ROLES

    @property
    def can_receive_payment(self):
        return self.role in self.PAYMENT_ROLES

    @property
    def can_handle_expenses(self):
        return self.role in self.EXPENSE_ROLES

    @property
    def can_close_cash(self):
        return self.role in self.CLOSING_ROLES

    def can_work_at_head_office(self):
        """Head Office expenses (no branch): the Owner, or expense staff
        who can see the head branch."""
        if self.can_see_all_branches:
            return True
        from branches.models import Branch
        return self.can_handle_expenses and Branch.objects.filter(
            pk__in=self.visible_branch_ids(), is_head=True).exists()

    @property
    def can_view_branch_list(self):
        """Used by the menu. Same roles as the branch list page."""
        return self.role in self.BRANCH_LIST_ROLES
