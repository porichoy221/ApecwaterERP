"""Report pages (Stage 9). Read-only; every figure comes from
`reports.services`, scoped to the branches the user may see."""

from django.views.generic import TemplateView

from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from . import services
from .forms import parse

ALL_ROLES = tuple(User.Role.values)
PROFIT_ROLES = (User.Role.OWNER, User.Role.MANAGER, User.Role.ACCOUNTANT)


class SalesReportView(RoleRequiredMixin, TemplateView):
    """Sales per day/month/year. A salesman sees only his own sales and no
    cost or profit (PERMISSIONS.md: own daily sales only)."""

    allowed_roles = ALL_ROLES
    template_name = 'reports/sales.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        form, ok = parse(self.request, user)
        ctx['form'] = form
        ctx['own_only'] = own = user.role == User.Role.SALESMAN
        if ok:
            d = form.cleaned_data
            args = dict(branches=form.branches(), start=d['start'], end=d['end'],
                        salesman=user if own else None)
            ctx['report'] = services.sales_report(group=('day' if own else d['group'] or 'day'), **args)
            ctx['money'] = services.money_received(**args)
        return ctx


class ProfitReportView(RoleRequiredMixin, TemplateView):
    allowed_roles = PROFIT_ROLES
    template_name = 'reports/profit.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        form, ok = parse(self.request, user)
        ctx['form'] = form
        if ok:
            d = form.cleaned_data
            head_office = form.all_branches() and user.can_work_at_head_office()
            ctx['head_office'] = head_office
            ctx['report'] = services.profit_report(branches=form.branches(), start=d['start'], end=d['end'],
                                                   head_office=head_office)
        return ctx
