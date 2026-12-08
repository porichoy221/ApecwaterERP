from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin


class RoleRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Only let users with one of `allowed_roles` open a page (others get 403)."""

    allowed_roles = ()

    def test_func(self):
        return self.request.user.role in self.allowed_roles
