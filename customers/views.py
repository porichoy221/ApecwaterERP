"""Customer list and forms. A customer's balances and payments are on the
customer account page in the `sales` app (balances come from sales)."""

from django.db.models import Q
from django.urls import reverse
from django.views.generic import CreateView, ListView, UpdateView

from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from .forms import CustomerForm
from .models import Customer, normalize_phone

ALL_ROLES = tuple(User.Role.values)


class CustomerListView(RoleRequiredMixin, ListView):
    allowed_roles = ALL_ROLES
    template_name = 'customers/list.html'
    context_object_name = 'customers'
    paginate_by = 50

    def get_queryset(self):
        qs = Customer.objects.all()
        q = self.request.GET.get('q', '').strip()
        if q:
            digits = normalize_phone(q)
            filters = Q(name__icontains=q)
            if digits:
                filters |= Q(phone__contains=digits)
            qs = qs.filter(filters)
        return qs


class CustomerFormMixin(RoleRequiredMixin):
    allowed_roles = User.PAYMENT_ROLES
    model = Customer
    form_class = CustomerForm
    template_name = 'inventory/form.html'

    def get_success_url(self):
        return reverse('sales_customer_account', args=[self.object.pk])


class CustomerCreateView(CustomerFormMixin, CreateView):
    extra_context = {'title': 'New customer'}

    def get_initial(self):
        return {'phone': self.request.GET.get('phone', '')}


class CustomerUpdateView(CustomerFormMixin, UpdateView):
    extra_context = {'title': 'Edit customer'}
