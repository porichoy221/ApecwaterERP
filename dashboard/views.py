from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView

from branches.models import Branch


class DashboardView(LoginRequiredMixin, TemplateView):
    """Home page after login. Every logged-in user may open it.

    It will show summary numbers from other modules (sales, stock...) as
    they are built. It only reads data; it never changes anything.
    """

    template_name = 'dashboard.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        ctx['branch_count'] = (
            Branch.objects.filter(is_active=True).count() if user.can_see_all_branches else None
        )
        return ctx
