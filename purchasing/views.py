"""Purchasing pages. Thin: check the role, call a service, show the result.

Viewing is company-wide for purchasing roles, because supplier balances are
company-wide (DECISIONS.md D-19). Entering purchases and payments is limited
to the user's own branches, and reversing to the Owner and Managers.
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views.generic import CreateView, DetailView, FormView, ListView, UpdateView

from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from . import services
from .forms import PurchaseForm, PurchaseItemFormSet, ReversalForm, SupplierForm, SupplierPaymentForm
from .models import Purchase, Supplier, SupplierPayment


def with_balance(queryset):
    """Add `balance` (what the company owes) to each supplier."""
    return queryset.order_by('name').annotate(balance=Coalesce(
        Sum('ledger_entries__amount'), Value(0), output_field=DecimalField(max_digits=12, decimal_places=2)))


class PurchasingPage(RoleRequiredMixin):
    allowed_roles = User.PURCHASE_ROLES


# --- Suppliers --------------------------------------------------------------

class SupplierListView(PurchasingPage, ListView):
    template_name = 'purchasing/supplier_list.html'
    context_object_name = 'suppliers'
    paginate_by = 50

    def get_queryset(self):
        qs = with_balance(Supplier.objects.all())
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(Q(name__icontains=q) | Q(phone__icontains=q))
        return qs


class SupplierFormMixin(PurchasingPage):
    model = Supplier
    form_class = SupplierForm
    template_name = 'inventory/form.html'

    def get_success_url(self):
        return reverse('purchasing_supplier', args=[self.object.pk])


class SupplierCreateView(SupplierFormMixin, CreateView):
    extra_context = {'title': 'New supplier'}


class SupplierUpdateView(SupplierFormMixin, UpdateView):
    extra_context = {'title': 'Edit supplier'}


class SupplierDetailView(PurchasingPage, DetailView):
    template_name = 'purchasing/supplier_detail.html'
    context_object_name = 'supplier'

    def get_queryset(self):
        return with_balance(Supplier.objects.all())

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['entries'] = self.object.ledger_entries.select_related(
            'branch', 'purchase', 'payment', 'payment__reversal', 'created_by')[:200]
        return ctx


# --- Purchases --------------------------------------------------------------

class PurchaseListView(PurchasingPage, ListView):
    template_name = 'purchasing/purchase_list.html'
    context_object_name = 'purchases'
    paginate_by = 50

    def get_queryset(self):
        return Purchase.objects.select_related('branch', 'supplier', 'reversal')


class PurchaseDetailView(PurchasingPage, DetailView):
    template_name = 'purchasing/purchase_detail.html'
    context_object_name = 'purchase'

    def get_queryset(self):
        return Purchase.objects.select_related('branch', 'supplier', 'created_by', 'reversal')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['items'] = self.object.items.select_related('product')
        ctx['payments'] = self.object.payments.select_related('reversal')
        ctx['can_reverse'] = (self.request.user.can_reverse and not self.object.is_reversed
                              and self.request.user.can_work_at_branch(self.object.branch))
        return ctx


class PurchaseCreateView(PurchasingPage, FormView):
    template_name = 'purchasing/purchase_form.html'
    form_class = PurchaseForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.setdefault('formset', PurchaseItemFormSet(self.request.POST or None, prefix='items'))
        return ctx

    def post(self, request, *args, **kwargs):
        form = self.get_form()
        formset = PurchaseItemFormSet(request.POST, prefix='items')
        if not (form.is_valid() and formset.is_valid()):
            return self.render_to_response(self.get_context_data(form=form, formset=formset))
        items = [f.as_item() for f in formset if f.as_item() is not None]
        d = form.cleaned_data
        try:
            # One transaction: if the purchase fails, a new supplier is not kept either.
            with transaction.atomic():
                purchase = services.create_purchase(
                    user=request.user, branch=d['branch'], supplier=form.get_supplier(request.user), items=items,
                    purchase_date=d['purchase_date'], bill_no=d['bill_no'], note=d['note'],
                    paid_amount=d['paid_amount'] or 0, payment_method=d['payment_method'] or None)
        except (services.PurchasingError, services.inventory_services.StockError) as error:
            form.add_error(None, str(error))
            return self.render_to_response(self.get_context_data(form=form, formset=formset))
        except ValidationError as error:
            form.add_error(None, ' '.join(error.messages))
            return self.render_to_response(self.get_context_data(form=form, formset=formset))
        added = ' New supplier added.' if getattr(form, 'supplier_created', False) else ''
        messages.success(request, f'Purchase #{purchase.pk} saved. Stock and supplier balance updated.{added}')
        return redirect('purchasing_purchase', pk=purchase.pk)


# --- Payments and reversals -------------------------------------------------

class SupplierPaymentView(PurchasingPage, FormView):
    template_name = 'inventory/form.html'
    form_class = SupplierPaymentForm

    def dispatch(self, request, *args, **kwargs):
        self.supplier = get_object_or_404(Supplier, pk=kwargs['pk'])
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['title'] = f'Pay {self.supplier}'
        ctx['intro'] = f'The company owes {self.supplier} {services.supplier_balance(self.supplier)} BDT.'
        return ctx

    def form_valid(self, form):
        d = form.cleaned_data
        try:
            services.pay_supplier(user=self.request.user, branch=d['branch'], supplier=self.supplier,
                                  amount=d['amount'], method=d['method'], paid_on=d['paid_on'], note=d['note'])
        except services.PurchasingError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, f'Payment of {d["amount"]} to {self.supplier} saved.')
        return redirect('purchasing_supplier', pk=self.supplier.pk)


class ReversalView(RoleRequiredMixin, FormView):
    """Base for the two reversal pages: ask for a reason, call the service."""

    allowed_roles = User.REVERSAL_ROLES
    template_name = 'inventory/form.html'
    form_class = ReversalForm

    def form_valid(self, form):
        try:
            self.reverse(form.cleaned_data['reason'])
        except services.PurchasingError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, self.done_message)
        return redirect(self.done_url)


class PurchaseReverseView(ReversalView):
    def dispatch(self, request, *args, **kwargs):
        self.purchase = get_object_or_404(Purchase, pk=kwargs['pk'])
        self.extra_context = {
            'title': f'Reverse purchase #{self.purchase.pk}',
            'intro': f'This takes the {self.purchase.supplier} goods back out of {self.purchase.branch} stock '
                     f'and removes {self.purchase.total} BDT from what we owe. It cannot be undone.'}
        self.done_message = f'Purchase #{self.purchase.pk} reversed.'
        self.done_url = reverse('purchasing_purchase', args=[self.purchase.pk])
        return super().dispatch(request, *args, **kwargs)

    def reverse(self, reason):
        services.reverse_purchase(user=self.request.user, purchase=self.purchase, reason=reason)


class PaymentReverseView(ReversalView):
    def dispatch(self, request, *args, **kwargs):
        self.payment = get_object_or_404(SupplierPayment, pk=kwargs['pk'])
        self.extra_context = {
            'title': f'Reverse payment #{self.payment.pk}',
            'intro': f'{self.payment.amount} BDT will be owed to {self.payment.supplier} again. '
                     'It cannot be undone.'}
        self.done_message = f'Payment #{self.payment.pk} reversed.'
        self.done_url = reverse('purchasing_supplier', args=[self.payment.supplier_id])
        return super().dispatch(request, *args, **kwargs)

    def reverse(self, reason):
        services.reverse_supplier_payment(user=self.request.user, payment=self.payment, reason=reason)
