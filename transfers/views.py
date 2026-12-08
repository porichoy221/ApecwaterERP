"""Transfer pages. Thin: check the role, call a service, show the result.
Every list and detail goes through `StockTransfer.objects.visible_to(user)`."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from django.views.generic import DetailView, FormView, ListView

from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from inventory import services as inventory_services
from . import services
from .forms import ReasonForm, StatusChangeForm, TransferForm, TransferItemFormSet
from .models import StockTransfer

ALL_ROLES = tuple(User.Role.values)
ERRORS = (services.TransferError, inventory_services.StockError)


class TransferListView(RoleRequiredMixin, ListView):
    allowed_roles = ALL_ROLES
    template_name = 'transfers/list.html'
    context_object_name = 'transfers'
    paginate_by = 50

    def get_queryset(self):
        qs = StockTransfer.objects.visible_to(self.request.user).select_related('from_branch', 'to_branch')
        status = self.request.GET.get('status', '')
        if status in StockTransfer.Status.values:
            qs = qs.filter(status=status)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['statuses'] = StockTransfer.Status.choices
        return ctx


class TransferDetailView(RoleRequiredMixin, DetailView):
    allowed_roles = ALL_ROLES
    template_name = 'transfers/detail.html'
    context_object_name = 'transfer'

    def get_queryset(self):
        return StockTransfer.objects.visible_to(self.request.user).select_related(
            'from_branch', 'to_branch', 'created_by', 'decided_by')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        t, user = self.object, self.request.user
        ctx['items'] = t.items.select_related('product')
        ctx['can_decide'] = t.is_pending and user.can_transfer and user.can_work_at_branch(t.to_branch)
        ctx['can_cancel'] = t.is_pending and user.can_transfer and user.can_work_at_branch(t.from_branch)
        ctx['can_change'] = bool(services.allowed_statuses(user, t))
        ctx['history'] = t.status_changes.select_related('changed_by')
        return ctx


class TransferCreateView(RoleRequiredMixin, FormView):
    allowed_roles = User.TRANSFER_ROLES
    template_name = 'transfers/form.html'
    form_class = TransferForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.setdefault('formset', TransferItemFormSet(self.request.POST or None, prefix='items'))
        return ctx

    def post(self, request, *args, **kwargs):
        form = self.get_form()
        formset = TransferItemFormSet(request.POST, prefix='items')
        if form.is_valid() and formset.is_valid():
            items = [f.as_item() for f in formset if f.as_item() is not None]
            try:
                transfer = services.send_transfer(
                    user=request.user, from_branch=form.cleaned_data['from_branch'],
                    to_branch=form.cleaned_data['to_branch'], items=items, note=form.cleaned_data['note'])
            except ERRORS as error:
                form.add_error(None, str(error))
            else:
                messages.success(request, f'Transfer #{transfer.pk} sent. The goods are in transit until '
                                          f'{transfer.to_branch} confirms.')
                return redirect('transfers_detail', pk=transfer.pk)
        return self.render_to_response(self.get_context_data(form=form, formset=formset))


class TransferActionMixin(RoleRequiredMixin):
    allowed_roles = User.TRANSFER_ROLES

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            self.transfer = get_object_or_404(StockTransfer.objects.visible_to(request.user), pk=kwargs['pk'])
        return super().dispatch(request, *args, **kwargs)

    def done(self, message):
        messages.success(self.request, message)
        return redirect('transfers_detail', pk=self.transfer.pk)


class TransferReceiveView(TransferActionMixin, View):
    """GET shows what will be received; POST confirms."""

    def get(self, request, pk):
        return render(request, 'transfers/receive.html', {
            'transfer': self.transfer, 'items': self.transfer.items.select_related('product')})

    def post(self, request, pk):
        try:
            services.receive_transfer(user=request.user, transfer=self.transfer)
        except ERRORS as error:
            messages.error(request, str(error))
            return redirect('transfers_detail', pk=pk)
        return self.done(f'Transfer #{pk} received. The stock is now available at {self.transfer.to_branch}.')


class ReasonActionView(TransferActionMixin, FormView):
    """Reject or cancel: ask for a reason, then call `self.service`."""

    template_name = 'inventory/form.html'
    form_class = ReasonForm

    def form_valid(self, form):
        try:
            self.run(form.cleaned_data['reason'])
        except ERRORS as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        return self.done(self.done_message)


class TransferRejectView(ReasonActionView):
    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['title'] = f'Reject transfer #{self.transfer.pk}'
        ctx['intro'] = f'The goods go back to {self.transfer.from_branch}.'
        return ctx

    def run(self, reason):
        services.reject_transfer(user=self.request.user, transfer=self.transfer, reason=reason)
        self.done_message = f'Transfer #{self.transfer.pk} rejected; goods returned to {self.transfer.from_branch}.'


class TransferCancelView(ReasonActionView):
    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['title'] = f'Cancel transfer #{self.transfer.pk}'
        ctx['intro'] = f'The goods go back into {self.transfer.from_branch} stock.'
        return ctx

    def run(self, reason):
        services.cancel_transfer(user=self.request.user, transfer=self.transfer, reason=reason)
        self.done_message = f'Transfer #{self.transfer.pk} cancelled; goods back in {self.transfer.from_branch}.'


class TransferStatusView(TransferActionMixin, FormView):
    """"Change status" page (owner request 2026-12-08, D-33): receive, reject
    or cancel a transfer in transit, or put a decided one back in transit
    (Owner/Manager, with a reason) and decide it again."""

    template_name = 'transfers/status.html'
    form_class = StatusChangeForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs.update(transfer=self.transfer, statuses=services.allowed_statuses(self.request.user, self.transfer))
        return kwargs

    def get(self, request, *args, **kwargs):
        if not services.allowed_statuses(request.user, self.transfer):
            messages.error(request, 'You may not change the status of this transfer.')
            return redirect('transfers_detail', pk=self.transfer.pk)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(transfer=self.transfer, items=self.transfer.items.select_related('product'))
        return ctx

    def form_valid(self, form):
        d = form.cleaned_data
        try:
            transfer = services.change_transfer_status(user=self.request.user, transfer=self.transfer,
                                                       status=d['status'], reason=d['reason'])
        except ERRORS as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        return self.done(f'Transfer #{transfer.pk} is now "{transfer.get_status_display()}". '
                         'The change is in its history.')
