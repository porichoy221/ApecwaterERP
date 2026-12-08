"""Sales and customer-account pages. Thin: check the role, call a service,
show the result. Lists go through `visible_to(user)`."""

from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import DecimalField, ExpressionWrapper, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.urls import reverse
from django.views.generic import DetailView, FormView, ListView, TemplateView

from common.printing import PrintAllMixin
from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from branches.models import Branch
from customers.models import Customer, normalize_phone
from inventory import services as inventory_services
from audit.services import record as audit
from . import services
from .forms import (
    PaymentLineFormSet, ReceivePaymentForm, RejectReturnForm, ReturnForm, ReturnLineFormSet, ReverseSaleForm,
    SaleForm, SaleLineFormSet,
)
from .models import CustomerLedgerEntry, CustomerPayment, PaymentAllocation, Sale, SaleReturn

ALL_ROLES = tuple(User.Role.values)
ZERO = services.ZERO
ERRORS = (services.SaleError, inventory_services.StockError)
MONEY_FIELD = DecimalField(max_digits=12, decimal_places=2)


def _sum_per_sale(model, field, **filters):
    """A subquery: the sum of `field` of `model` rows of each sale (0 if none).
    Subqueries, not joins, so the two sums cannot multiply each other."""
    rows = (model.objects.filter(sale=OuterRef('pk'), **filters).order_by()
            .values('sale').annotate(s=Sum(field)).values('s'))
    return Coalesce(Subquery(rows, output_field=MONEY_FIELD), Value(0), output_field=MONEY_FIELD)


def with_paid(queryset):
    """Add `paid`, `returned` and `due` to each sale (so templates do no
    arithmetic). due = total - paid - returned (D-25)."""
    return queryset.annotate(
        paid=_sum_per_sale(PaymentAllocation, 'amount', payment__reversal__isnull=True),
        returned=_sum_per_sale(SaleReturn, 'applied_to_invoice', status=SaleReturn.Status.APPROVED),
    ).annotate(due=ExpressionWrapper(F('total') - F('paid') - F('returned'), output_field=MONEY_FIELD))


class SaleListView(RoleRequiredMixin, PrintAllMixin, ListView):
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
        ctx['returned'] = services.amount_returned(sale)
        ctx['due'] = services.amount_due(sale)
        ctx['returns'] = sale.returns.select_related('branch').prefetch_related('items__sale_item__product')
        user = self.request.user
        ctx['can_return'] = user.can_sell and user.can_work_at_branch(sale.branch)
        ctx['reversal'] = sale.reversal
        ctx['can_reverse'] = (user.can_reverse and user.can_work_at_branch(sale.branch) and ctx['reversal'] is None
                              and any(services.quantity_returned(i) < i.quantity for i in ctx['items']))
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
        audit(user=self.request.user, action='receipt.opened', obj=self.object, description=self.object.invoice_no,
              details={'copy': self.kwargs['copy']})
        # Allocations from payments taken with this sale vs. from earlier
        # payments (an advance or a later due payment). Today's money that did
        # not go to this invoice paid older dues or became an advance.
        zero = services.money(0)
        live = [a for a in ctx['allocations'] if not a.payment.is_reversed]
        from_today = sum((a.amount for a in live if a.payment.sale_id == self.object.pk), start=zero)
        ctx['payments'] = [p for p in ctx['payments'] if not p.is_reversed]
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
            sale__isnull=True, sale_return__isnull=True, customer__isnull=False).select_related(
            'branch', 'customer', 'received_by')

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
        initial = {'customer_phone': self.request.GET.get('phone', '')}
        exchange = self.exchange_return()
        if exchange is not None:
            initial.update(branch=exchange.branch_id, note=f'Exchange for return {exchange.number} '
                                                           f'(invoice {exchange.sale.invoice_no})')
        return initial

    def exchange_return(self):
        """The approved exchange this sale is for (?exchange=<return id>), or None."""
        pk = self.request.GET.get('exchange', '')
        if not pk.isdigit():
            return None
        return (SaleReturn.objects.visible_to(self.request.user)
                .filter(pk=pk, is_exchange=True, status=SaleReturn.Status.APPROVED)
                .select_related('sale', 'customer', 'branch').first())

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        data = self.request.POST or None
        ctx.setdefault('lines', SaleLineFormSet(data, prefix='lines'))
        ctx.setdefault('pays', PaymentLineFormSet(data, prefix='pays'))
        exchange = self.exchange_return()
        if exchange is not None:
            ctx['exchange'] = exchange
            ctx['exchange_advance'] = -min(services.customer_balance(exchange.customer, exchange.branch), ZERO)
        return ctx

    def post(self, request, *args, **kwargs):
        form = self.get_form()
        lines = SaleLineFormSet(request.POST, prefix='lines')
        pays = PaymentLineFormSet(request.POST, prefix='pays')
        if form.is_valid() and lines.is_valid() and pays.is_valid():
            try:
                # One transaction: if the sale fails, the new customer is not kept either.
                with transaction.atomic():
                    sale = services.create_sale(
                        user=request.user, branch=form.cleaned_data['branch'],
                        customer=form.customer(request.user),
                        lines=[f.as_line() for f in lines if f.as_line() is not None],
                        invoice_discount=form.invoice_discount(),
                        payments=[f.as_payment() for f in pays if f.as_payment() is not None],
                        note=form.cleaned_data['note'])
            except ValidationError as error:
                form.add_error(None, ' '.join(error.messages))
            except ERRORS as error:
                form.add_error(None, str(error))
            else:
                added = ' New customer added.' if getattr(form, 'customer_created', False) else ''
                messages.success(request, f'Sale {sale.invoice_no} saved.{added}')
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
            'branch', 'sale', 'payment', 'created_by', 'sale_return__branch')[:200]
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


# --- Returns and exchanges (Stage 7, D-25) --------------------------------------

class ReturnCreateView(RoleRequiredMixin, FormView):
    """Return items of one invoice, at the invoice's own branch."""

    allowed_roles = User.SALES_ROLES
    template_name = 'sales/return_form.html'
    form_class = ReturnForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            self.sale = get_object_or_404(Sale.objects.visible_to(request.user), pk=kwargs['pk'])
            if not request.user.can_work_at_branch(self.sale.branch):
                raise PermissionDenied('Returns are taken only at the branch of the sale.')
            self.items = list(self.sale.items.select_related('product'))
            for item in self.items:
                item.returnable = item.quantity - services.quantity_returned(item)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['sale'] = self.sale
        lines = kwargs.get('lines') or ReturnLineFormSet(self.request.POST or None, prefix='lines',
                                                         initial=[{} for _ in self.items])
        ctx['rows'] = list(zip(self.items, lines))
        ctx['lines'] = lines
        ctx['needs_approval'] = not self.request.user.can_reverse
        return ctx

    def post(self, request, *args, **kwargs):
        form = self.get_form()
        lines = ReturnLineFormSet(request.POST, prefix='lines', initial=[{} for _ in self.items])
        if form.is_valid() and lines.is_valid():
            d = form.cleaned_data
            chosen = [f.as_line(item) for item, f in zip(self.items, lines)]
            try:
                with transaction.atomic():      # a failed return adds no customer either
                    customer = None if self.sale.customer else form.walk_in_customer(request.user)
                    ret = services.create_return(
                        user=request.user, sale=self.sale, lines=[line for line in chosen if line],
                        settlement=form.money_settlement(), refund_method=d['refund_method'],
                        customer=customer, note=d['note'], is_exchange=form.is_exchange())
            except ValidationError as error:
                form.add_error(None, ' '.join(error.messages))
            except ERRORS as error:
                form.add_error(None, str(error))
            else:
                if ret.is_pending:
                    then = (' After approval, open the return and click "Make exchange sale".'
                            if ret.is_exchange else '')
                    messages.success(request, f'Return {ret.number} saved. It waits for an Owner or Manager '
                                              f'to approve it; stock and money change only then.{then}')
                    return redirect('sales_return_detail', pk=ret.pk)
                if ret.is_exchange:
                    messages.success(request, f'Return {ret.number} approved: {ret.credit_total} is kept as credit. '
                                              'Now add the new items; the credit pays for them.')
                    return redirect(exchange_sale_url(ret))
                messages.success(request, f'Return {ret.number} approved. {return_summary(ret)}')
                return redirect('sales_return_detail', pk=ret.pk)
        return self.render_to_response(self.get_context_data(form=form, lines=lines))


def exchange_sale_url(ret):
    """New-sale page for the other items of an exchange: same customer and
    branch, linked to the return (D-32)."""
    query = urlencode({'phone': ret.customer.phone, 'branch': ret.branch_id, 'exchange': ret.pk})
    return f"{reverse('sales_create')}?{query}"


class ReturnStartView(RoleRequiredMixin, TemplateView):
    """Start a return or exchange from the Returns page: find the invoice by
    number, customer phone or name. Only invoices of branches where the user
    may take returns are listed."""

    allowed_roles = User.SALES_ROLES
    template_name = 'sales/return_start.html'

    def get(self, request, *args, **kwargs):
        q = request.GET.get('q', '').strip()
        if q:
            exact = self.invoices().filter(invoice_no__iexact=q).first()
            if exact:
                return redirect('sales_return_create', pk=exact.pk)
        return super().get(request, *args, **kwargs)

    def invoices(self):
        user = self.request.user
        branch_ids = [b.pk for b in Branch.objects.visible_to(user) if user.can_work_at_branch(b)]
        return Sale.objects.visible_to(user).filter(branch_id__in=branch_ids).select_related('branch', 'customer')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        q = self.request.GET.get('q', '').strip()
        ctx['q'] = q
        if q:
            digits = normalize_phone(q).lstrip('+')
            filters = Q(invoice_no__icontains=q) | Q(customer__name__icontains=q)
            if len(digits) >= 4:
                filters |= Q(customer__phone__contains=digits)
            ctx['sales'] = self.invoices().filter(filters).order_by('-created_at', '-pk')[:30]
        return ctx


def return_summary(ret):
    """One sentence on where the money of an approved return went."""
    parts = []
    if ret.applied_to_invoice:
        parts.append(f'{ret.applied_to_invoice} taken off the due of {ret.sale.invoice_no}')
    if ret.refunded:
        parts.append(f'give back {ret.refunded} by {ret.get_refund_method_display()}')
    if ret.credited:
        parts.append(f'{ret.credited} kept as credit for {ret.customer}')
    if not parts:
        return 'Nothing to pay back (value 0).'
    text = '; '.join(parts) + '.'
    return text[0].upper() + text[1:]


class ReturnListView(RoleRequiredMixin, PrintAllMixin, ListView):
    allowed_roles = ALL_ROLES
    template_name = 'sales/return_list.html'
    context_object_name = 'returns'
    paginate_by = 50

    def get_queryset(self):
        qs = SaleReturn.objects.visible_to(self.request.user).select_related(
            'branch', 'sale', 'customer', 'requested_by')
        status = self.request.GET.get('status', '')
        if status in SaleReturn.Status.values:
            qs = qs.filter(status=status)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['statuses'] = SaleReturn.Status.choices
        ctx['status'] = self.request.GET.get('status', '')
        return ctx


class ReturnDetailView(RoleRequiredMixin, DetailView):
    allowed_roles = ALL_ROLES
    template_name = 'sales/return_detail.html'
    context_object_name = 'ret'

    def get_queryset(self):
        return SaleReturn.objects.visible_to(self.request.user).select_related(
            'branch', 'sale', 'customer', 'requested_by', 'decided_by')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ret, user = self.object, self.request.user
        ctx['items'] = ret.items.select_related('sale_item__product')
        ctx['can_decide'] = ret.is_pending and user.can_reverse and user.can_work_at_branch(ret.branch)
        ctx['reject_form'] = kwargs.get('reject_form') or RejectReturnForm()
        ctx['summary'] = return_summary(ret) if ret.status == SaleReturn.Status.APPROVED else ''
        if ret.is_exchange and ret.status == SaleReturn.Status.APPROVED:
            ctx['exchange_url'] = exchange_sale_url(ret)
        return ctx


class ReturnDecideView(RoleRequiredMixin, View):
    """POST only: approve, or reject with a reason."""

    allowed_roles = User.REVERSAL_ROLES

    def post(self, request, pk, action):
        ret = get_object_or_404(SaleReturn.objects.visible_to(request.user), pk=pk)
        try:
            if action == 'approve':
                services.approve_return(user=request.user, sale_return=ret)
                ret.refresh_from_db()
                messages.success(request, f'Return {ret.number} approved. {return_summary(ret)}')
            elif action == 'reject':
                form = RejectReturnForm(request.POST)
                if not form.is_valid():
                    messages.error(request, 'A reason is required to reject a return.')
                    return redirect('sales_return_detail', pk=ret.pk)
                services.reject_return(user=request.user, sale_return=ret, reason=form.cleaned_data['reason'])
                messages.success(request, f'Return {ret.number} rejected. Nothing changed.')
            else:
                raise Http404('Unknown action.')
        except ERRORS as error:
            messages.error(request, str(error))
        return redirect('sales_return_detail', pk=ret.pk)


class ReturnReceiptView(ReturnDetailView):
    """Printable return receipt, customer or office copy; only for an
    approved return. Prints only when the user clicks Print (D-24)."""

    template_name = 'sales/return_receipt.html'

    def get_queryset(self):
        return super().get_queryset().filter(status=SaleReturn.Status.APPROVED)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(receipt_copy(self.kwargs['copy']))
        return ctx


# --- Reversals (Stage 10, D-28) --------------------------------------------------

class SaleReverseView(RoleRequiredMixin, FormView):
    """Cancel a whole sale entered by mistake: Owner or Manager, with a reason."""

    allowed_roles = User.REVERSAL_ROLES
    template_name = 'inventory/form.html'
    form_class = ReverseSaleForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            self.sale = get_object_or_404(Sale.objects.visible_to(request.user), pk=kwargs['pk'])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['title'] = f'Reverse sale {self.sale.invoice_no}'
        ctx['intro'] = ('Everything not yet returned goes back to stock. The value first comes off any amount still '
                        'due on this invoice; the rest is given back or kept as credit. The invoice itself stays, '
                        'marked as reversed.')
        return ctx

    def form_valid(self, form):
        d = form.cleaned_data
        try:
            ret = services.reverse_sale(user=self.request.user, sale=self.sale, reason=d['reason'],
                                        settlement=d['settlement'], refund_method=d['refund_method'],
                                        customer=d['customer_phone'])
        except ERRORS as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, f'Sale {self.sale.invoice_no} reversed. {return_summary(ret)}')
        return redirect('sales_detail', pk=self.sale.pk)


class PaymentReverseView(RoleRequiredMixin, FormView):
    """Cancel a customer payment entered by mistake: Owner or Manager, with a reason."""

    allowed_roles = User.REVERSAL_ROLES
    template_name = 'inventory/form.html'
    form_class = RejectReturnForm   # one required "reason" field

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            self.payment = get_object_or_404(CustomerPayment.objects.visible_to(request.user).filter(
                customer__isnull=False), pk=kwargs['pk'])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        p = self.payment
        ctx['title'] = f'Reverse payment of {p.amount} ({p.get_method_display()}) from {p.customer}'
        ctx['intro'] = 'The money is owed again: the invoices it paid become due again.'
        return ctx

    def form_valid(self, form):
        try:
            services.reverse_payment(user=self.request.user, payment=self.payment, reason=form.cleaned_data['reason'])
        except ERRORS as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, f'Payment of {self.payment.amount} reversed.')
        return redirect('sales_customer_account', pk=self.payment.customer_id)
