"""Who may open which page.

Each page (view) lists its allowed roles, e.g.
`allowed_roles = User.BRANCH_LIST_ROLES` or `(User.Role.OWNER,)`.
"""

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin


class RoleRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Only let users with one of `allowed_roles` open a page.

    Not logged in -> sent to the login page. Logged in with another role -> 403.
    """

    allowed_roles = ()

    def test_func(self):
        return self.request.user.role in self.allowed_roles
