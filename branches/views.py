from django.views.generic import ListView

from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from .models import Branch


class BranchListView(RoleRequiredMixin, ListView):
    """Owner sees every branch; a manager sees only their own."""

    allowed_roles = User.BRANCH_LIST_ROLES
    template_name = 'branches/list.html'
    context_object_name = 'branches'

    def get_queryset(self):
        return Branch.objects.visible_to(self.request.user)
