"""Sales and customer-account pages. Thin: check the role, call a service,
show the result. Lists go through `visible_to(user)`."""

from django.contrib import messages
from django.db.models import DecimalField, ExpressionWrapper, F, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.views.generic import DetailView, FormView, ListView

from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from branches.models import Branch
from customers.models import Customer
from inventory import services as inventory_services
from . import services
from .forms import PaymentLineFormSet, ReceivePaymentForm, SaleForm, SaleLineFormSet
from .models import CustomerLedgerEntry, CustomerPayment, Sale

ALL_ROLES = tuple(User.Role.values)
ERRORS = (services.SaleError, inventory_services.StockError)
MONEY_FIELD = DecimalField(max_digits=12, decimal_places=2)


def with_paid(queryset):
    """Add `paid` and `due` to each sale (so templates do no arithmetic)."""
    return queryset.annotate(
        paid=Coalesce(Sum('allocations__amount'), Value(0), output_field=MONEY_FIELD),
    ).annotate(due=ExpressionWrapper(F('total') - F('paid'), output_field=MONEY_FIELD))


class SaleListView(RoleRequiredMixin, ListView):
    allowed_roles = ALL_ROLES
    template_name = 'sales/list.html'
    context_object_name = 'sales'
    paginate_by = 50

    def get_queryset(self):
        qs = with_paid(Sale.objects.visible_to(self.request.user).select_related('branch', 'customer', 'salesman'))
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(Q(invoice_no__icontains=q) | Q(customer__phone__contains=q)
                           | Q(customer__name__icontains=q))
        return qs.order_by('-created_at', '-pk')


class SaleDetailView(RoleRequiredMixin, DetailView):
    """The invoice page. Its Print buttons open SaleReceiptView."""

    allowed_roles = ALL_ROLES
    template_name = 'sales/detail.html'
    context_object_name = 'sale'

    def get_queryset(self):
        return Sale.objects.visible_to(self.request.user).select_related('branch', 'customer', 'salesman')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        sale = self.object
        ctx['items'] = sale.items.select_related('product')
        ctx['payments'] = sale.payments.all()
        ctx['allocations'] = sale.allocations.select_related('payment')
        ctx['paid'] = services.amount_paid(sale)
        ctx['due'] = sale.total - ctx['paid']
        return ctx


RECEIPT_COPIES = {'customer': 'Customer copy', 'office': 'Office copy'}


def receipt_copy(copy):
    """Template values for the copy asked for in the URL; 404 if unknown."""
    if copy not in RECEIPT_COPIES:
        raise Http404('Unknown receipt copy.')
    return {'copy_label': RECEIPT_COPIES[copy], 'is_office_copy': copy == 'office'}


class SaleReceiptView(SaleDetailView):
    """A printable receipt (Stage 6). Two copies: `customer` (the money
    receipt, given to the customer) and `office` (optional, kept by the shop).
    Nothing prints by itself: the page opens and the user clicks Print
    (owner, 2026-12-08). Same visibility as the invoice page."""

    template_name = 'sales/receipt.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(receipt_copy(self.kwargs['copy']))
        # Allocations from payments taken with this sale vs. from earlier
        # payments (an advance or a later due payment). Today's money that did
        # not go to this invoice paid older dues or became an advance.
        zero = services.money(0)
        from_today = sum((a.amount for a in ctx['allocations'] if a.payment.sale_id == self.object.pk), start=zero)
        received = sum((p.amount for p in ctx['payments']), start=zero)
        ctx['other_paid'] = ctx['paid'] - from_today
        ctx['received_not_for_this_invoice'] = received - from_today
        return ctx


class PaymentReceiptView(RoleRequiredMixin, DetailView):
    """A printable receipt for money received on the customer account page
    (old dues or an advance; owner, 2026-12-08). Customer and office copy,
    printed only when the user clicks Print. Payments taken with a sale are
    on that sale's receipt, so they are not shown here (404)."""

    allowed_roles = ALL_ROLES
    template_name = 'sales/payment_receipt.html'
    context_object_name = 'payment'

    def get_queryset(self):
        return CustomerPayment.objects.visible_to(self.request.user).filter(
            sale__isnull=True, customer__isnull=False).select_related('branch', 'customer', 'received_by')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(receipt_copy(self.kwargs['copy']))
        payment = self.object
        ctx['receipt_no'] = f'{payment.branch.code}-P{payment.pk:06d}'
        ctx['allocations'] = payment.allocations.select_related('sale').order_by('sale__created_at', 'pk')
        ctx['advance_left'] = services.unallocated(payment)
        ctx['balance'] = services.customer_balance(payment.customer, payment.branch)
        return ctx


class SaleCreateView(RoleRequiredMixin, FormView):
    allowed_roles = User.SALES_ROLES
    template_name = 'sales/form.html'
    form_class = SaleForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_initial(self):
        return {'customer_phone': self.request.GET.get('phone', '')}

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        data = self.request.POST or None
        ctx.setdefault('lines', SaleLineFormSet(data, prefix='lines'))
        ctx.setdefault('pays', PaymentLineFormSet(data, prefix='pays'))
        return ctx

    def post(self, request, *args, **kwargs):
        form = self.get_form()
        lines = SaleLineFormSet(request.POST, prefix='lines')
        pays = PaymentLineFormSet(request.POST, prefix='pays')
        if form.is_valid() and lines.is_valid() and pays.is_valid():
            try:
                sale = services.create_sale(
                    user=request.user, branch=form.cleaned_data['branch'],
                    customer=form.cleaned_data['customer_phone'],
                    lines=[f.as_line() for f in lines if f.as_line() is not None],
                    invoice_discount=form.invoice_discount(),
                    payments=[f.as_payment() for f in pays if f.as_payment() is not None],
                    note=form.cleaned_data['note'])
            except ERRORS as error:
                form.add_error(None, str(error))
            else:
                messages.success(request, f'Sale {sale.invoice_no} saved.')
                return redirect('sales_detail', pk=sale.pk)
        return self.render_to_response(self.get_context_data(form=form, lines=lines, pays=pays))


class CustomerAccountView(RoleRequiredMixin, DetailView):
    """A customer's balance at each branch the user can see, open invoices
    and ledger lines."""

    allowed_roles = ALL_ROLES
    template_name = 'sales/customer_account.html'
    context_object_name = 'customer'
    model = Customer

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user, customer = self.request.user, self.object
        branches = Branch.objects.visible_to(user)
        ctx['balances'] = [(b, services.customer_balance(customer, b)) for b in branches]
        sales = with_paid(Sale.objects.visible_to(user).filter(customer=customer).select_related('branch'))
        ctx['sales'] = sales.order_by('-created_at', '-pk')[:100]
        ctx['entries'] = CustomerLedgerEntry.objects.visible_to(user).filter(customer=customer).select_related(
            'branch', 'sale', 'payment', 'created_by')[:200]
        return ctx


class ReceivePaymentView(RoleRequiredMixin, FormView):
    allowed_roles = User.PAYMENT_ROLES
    template_name = 'inventory/form.html'
    form_class = ReceivePaymentForm

    def dispatch(self, request, *args, **kwargs):
        self.customer = get_object_or_404(Customer, pk=kwargs['pk'])
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['title'] = f'Receive payment from {self.customer}'
        ctx['intro'] = ('The payment first pays the oldest unpaid invoices at the chosen branch; '
                        'anything left is kept as an advance at that branch and used on the next purchase.')
        return ctx

    def form_valid(self, form):
        d = form.cleaned_data
        try:
            services.receive_payment(user=self.request.user, branch=d['branch'], customer=self.customer,
                                     amount=d['amount'], method=d['method'], note=d['note'])
        except services.SaleError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        balance = services.customer_balance(self.customer, d['branch'])
        state = f'due {balance}' if balance > 0 else (f'advance {-balance}' if balance < 0 else 'nothing due')
        messages.success(self.request, f'Payment of {d["amount"]} saved. At {d["branch"]}: {state}. '
                                       'Print the receipt from the ledger below.')
        return redirect('sales_customer_account', pk=self.customer.pk)
