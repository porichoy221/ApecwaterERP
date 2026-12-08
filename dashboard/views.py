from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q, Sum
from django.shortcuts import redirect
from django.utils import timezone
from django.views.generic import TemplateView

from branches.models import Branch
from customers.models import Customer
from inventory.models import Product
from reports import services as report_services
from sales.models import Sale
from sales.views import with_paid
from transfers.models import StockTransfer

ZERO = report_services.ZERO


class DashboardView(LoginRequiredMixin, TemplateView):
    """Home page after login: today's numbers for the branches you can see.

    It only reads data; it never changes anything. A salesman sees only his
    own sales and money, like in Reports (D-27).
    """

    template_name = 'dashboard.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        today = timezone.localdate()
        branches = Branch.objects.visible_to(user)
        own = user.role == user.Role.SALESMAN
        sales_today = report_services.sales_report(
            branches=branches, start=today, end=today, salesman=user if own else None)['totals']
        money_today = report_services.money_received(
            branches=branches, start=today, end=today, salesman=user if own else None)
        sales = with_paid(Sale.objects.visible_to(user).select_related('branch', 'customer'))
        if own:
            sales = sales.filter(salesman=user)
        ctx.update(
            today=today,
            branch_count=branches.filter(is_active=True).count(),
            net_sales=sales_today['net_sales'] - sales_today['returns'],
            invoices=sales_today['invoices'],
            money_in=money_today['received'] - money_today['refunded'],
            dues=sales.filter(due__gt=0).aggregate(s=Sum('due'))['s'] or ZERO,
            to_receive=StockTransfer.objects.filter(
                status=StockTransfer.Status.PENDING, to_branch__in=branches).count(),
            recent_sales=sales.order_by('-created_at', '-pk')[:8],
            own_only=own,
        )
        return ctx


class SearchView(LoginRequiredMixin, TemplateView):
    """The search box in the top bar: invoices, customers and products.

    An exact invoice number opens that invoice straight away. Invoices are
    limited to the branches the user may see (rule 3).
    """

    template_name = 'search.html'
    LIMIT = 10

    def get(self, request, *args, **kwargs):
        q = request.GET.get('q', '').strip()
        if q:
            exact = Sale.objects.visible_to(request.user).filter(invoice_no__iexact=q).first()
            if exact:
                return redirect('sales_detail', exact.pk)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        q = self.request.GET.get('q', '').strip()
        ctx['search_query'] = q
        if q:
            digits = ''.join(ch for ch in q if ch.isdigit())
            customer_filter = Q(name__icontains=q) | (Q(phone__contains=digits) if digits else Q(pk__in=[]))
            ctx['sales'] = (with_paid(Sale.objects.visible_to(self.request.user).select_related('branch', 'customer'))
                            .filter(Q(invoice_no__icontains=q) | Q(customer__name__icontains=q)
                                    | (Q(customer__phone__contains=digits) if digits else Q(pk__in=[])))
                            .order_by('-created_at')[:self.LIMIT])
            ctx['customers'] = Customer.objects.filter(customer_filter).order_by('name')[:self.LIMIT]
            ctx['products'] = (Product.objects.filter(Q(code__icontains=q) | Q(name__icontains=q)
                                                      | Q(model_name__icontains=q)).order_by('name')[:self.LIMIT])
        return ctx
