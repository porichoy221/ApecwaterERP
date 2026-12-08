"""Inventory pages. Views stay thin: check the role, call a service, show
the result. Every list goes through a `visible_to(user)` filter."""

from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.generic import CreateView, FormView, ListView, UpdateView

from audit.services import record as audit
from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from branches.models import Branch
from . import services
from .forms import AdjustmentForm, CategoryForm, OpeningStockForm, ProductForm
from .models import Category, Product, Stock, StockMovement

ALL_ROLES = tuple(User.Role.values)


# --- Catalogue (shared by all branches) -------------------------------------

class ProductListView(RoleRequiredMixin, ListView):
    allowed_roles = ALL_ROLES
    template_name = 'inventory/product_list.html'
    context_object_name = 'products'
    paginate_by = 50

    def get_queryset(self):
        qs = Product.objects.select_related('category')
        # Everyone sees buying, selling and minimum prices (owner, 2026-12-08);
        # only catalogue editors see inactive products.
        if not self.request.user.can_edit_catalogue:
            qs = qs.filter(is_active=True)
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(Q(code__icontains=q) | Q(name__icontains=q) | Q(model_name__icontains=q))
        return qs


class ProductFormMixin(RoleRequiredMixin):
    allowed_roles = User.CATALOGUE_EDIT_ROLES
    model = Product
    form_class = ProductForm
    template_name = 'inventory/form.html'
    success_url = reverse_lazy('inventory_products')

    def form_valid(self, form):
        # Log what changed (prices especially): AUDIT_LOGGING.md, master data.
        changes = {f: [form.initial.get(f), form.cleaned_data.get(f)] for f in form.changed_data}
        with transaction.atomic():
            response = super().form_valid(form)
            audit(user=self.request.user, action='product.created' if not form.initial else 'product.changed',
                  obj=self.object, details=changes)
        messages.success(self.request, f'Product {form.instance.code} saved.')
        return response


class ProductCreateView(ProductFormMixin, CreateView):
    extra_context = {'title': 'New product'}


class ProductUpdateView(ProductFormMixin, UpdateView):
    extra_context = {'title': 'Edit product'}


class CategoryListView(RoleRequiredMixin, ListView):
    allowed_roles = User.CATALOGUE_EDIT_ROLES
    model = Category
    template_name = 'inventory/category_list.html'
    context_object_name = 'categories'


class CategoryFormMixin(RoleRequiredMixin):
    allowed_roles = User.CATALOGUE_EDIT_ROLES
    model = Category
    form_class = CategoryForm
    template_name = 'inventory/form.html'
    success_url = reverse_lazy('inventory_categories')


class CategoryCreateView(CategoryFormMixin, CreateView):
    extra_context = {'title': 'New category'}


class CategoryUpdateView(CategoryFormMixin, UpdateView):
    extra_context = {'title': 'Edit category'}


# --- Stock (per branch) ------------------------------------------------------

class BranchFilterMixin:
    """Optional ?branch=<id> filter, limited to branches the user may see."""

    def selected_branch(self):
        branch_id = self.request.GET.get('branch', '')
        if not branch_id.isdigit():
            return None
        return Branch.objects.visible_to(self.request.user).filter(pk=branch_id).first()

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['branches'] = Branch.objects.visible_to(self.request.user)
        ctx['selected_branch'] = self.selected_branch()
        return ctx


class StockListView(RoleRequiredMixin, BranchFilterMixin, ListView):
    allowed_roles = ALL_ROLES
    template_name = 'inventory/stock_list.html'
    context_object_name = 'rows'
    paginate_by = 100

    def get_queryset(self):
        qs = Stock.objects.visible_to(self.request.user).select_related('branch', 'product')
        branch = self.selected_branch()
        if branch:
            qs = qs.filter(branch=branch)
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(Q(product__code__icontains=q) | Q(product__name__icontains=q))
        return qs


class MovementListView(RoleRequiredMixin, BranchFilterMixin, ListView):
    allowed_roles = ALL_ROLES
    template_name = 'inventory/movement_list.html'
    context_object_name = 'movements'
    paginate_by = 50

    def get_queryset(self):
        qs = StockMovement.objects.visible_to(self.request.user).select_related(
            'branch', 'product', 'created_by')
        branch = self.selected_branch()
        if branch:
            qs = qs.filter(branch=branch)
        product_id = self.request.GET.get('product', '')
        if product_id.isdigit():
            qs = qs.filter(product_id=product_id)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        product_id = self.request.GET.get('product', '')
        ctx['selected_product'] = Product.objects.filter(pk=product_id).first() if product_id.isdigit() else None
        return ctx


class StockChangeView(RoleRequiredMixin, FormView):
    """Base for the opening-stock and adjustment pages."""

    allowed_roles = User.STOCK_CHANGE_ROLES
    template_name = 'inventory/form.html'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        try:
            movement = self.run_service(form)
        except services.StockError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(
            self.request,
            f'{movement.get_movement_type_display()} saved: {movement.product.code} at '
            f'{movement.branch} is now {movement.quantity_after.normalize():f}.')
        return redirect(f"{reverse_lazy('inventory_movements')}?branch={movement.branch_id}")


class OpeningStockView(StockChangeView):
    form_class = OpeningStockForm
    extra_context = {'title': 'Enter opening stock',
                     'intro': 'Use this once per branch and product, for stock the branch '
                              'already had before using the system.'}

    def run_service(self, form):
        d = form.cleaned_data
        return services.enter_opening_stock(
            user=self.request.user, branch=d['branch'], product=d['product'],
            quantity=d['quantity'], note=d['note'])


class AdjustmentView(StockChangeView):
    form_class = AdjustmentForm
    extra_context = {'title': 'Adjust stock',
                     'intro': 'Correct a branch stock count (damage, loss, counting mistake). '
                              'A reason is required and is kept in the history forever.'}

    def run_service(self, form):
        d = form.cleaned_data
        return services.adjust_stock(
            user=self.request.user, branch=d['branch'], product=d['product'],
            change=form.signed_change(), reason=d['reason'])
