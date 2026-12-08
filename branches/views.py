from django.views.generic import ListView, TemplateView
from django.contrib.auth.mixins import LoginRequiredMixin

from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from .models import Branch


class DashboardView(LoginRequiredMixin, TemplateView):
    template_name = 'dashboard.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        ctx['branch_count'] = Branch.objects.filter(is_active=True).count() if user.can_see_all_branches else None
        return ctx


class BranchListView(RoleRequiredMixin, ListView):
    """Owner sees every branch; a manager sees only their own."""

    allowed_roles = (User.Role.OWNER, User.Role.MANAGER)
    template_name = 'branches/list.html'
    context_object_name = 'branches'

    def get_queryset(self):
        qs = Branch.objects.all()
        user = self.request.user
        if not user.can_see_all_branches:
            qs = qs.filter(pk=user.branch_id)
        return qs
