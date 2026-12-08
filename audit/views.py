"""The audit log page (Stage 10): Owner sees everything, a Manager the
entries of their branches. Read-only."""

from django.views.generic import ListView

from common.printing import PrintAllMixin
from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from branches.models import Branch
from .models import AuditLog


class AuditLogView(RoleRequiredMixin, PrintAllMixin, ListView):
    allowed_roles = (User.Role.OWNER, User.Role.MANAGER)
    template_name = 'audit/list.html'
    context_object_name = 'entries'
    paginate_by = 100

    def get_queryset(self):
        qs = AuditLog.objects.visible_to(self.request.user).select_related('user', 'branch')
        g = self.request.GET
        if g.get('start'):
            qs = qs.filter(timestamp__date__gte=g['start'])
        if g.get('end'):
            qs = qs.filter(timestamp__date__lte=g['end'])
        if g.get('action'):
            qs = qs.filter(action__startswith=g['action'])
        if g.get('user'):
            qs = qs.filter(user__username__icontains=g['user'])
        if g.get('branch', '').isdigit():
            qs = qs.filter(branch_id=g['branch'])
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['branches'] = Branch.objects.visible_to(self.request.user)
        ctx['actions'] = sorted({a.split('.')[0] for a in AuditLog.objects.values_list('action', flat=True)
                                 .distinct()})
        ctx['q'] = self.request.GET
        return ctx
