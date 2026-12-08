"""Expense and cash-closing pages (Stage 8). Thin: check the role, call a
service, show the result. Lists go through `visible_to(user)`."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, DetailView, FormView, ListView, UpdateView

from common.printing import PrintAllMixin
from accounts.models import User
from accounts.permissions import RoleRequiredMixin
from . import services
from .forms import CashClosingForm, EmployeeForm, ExpenseForm, ReasonForm
from .models import CashClosing, Employee, Expense


class ExpenseListView(RoleRequiredMixin, PrintAllMixin, ListView):
    allowed_roles = User.EXPENSE_ROLES
    template_name = 'expenses/list.html'
    context_object_name = 'expenses'
    paginate_by = 50

    def get_queryset(self):
        return Expense.objects.visible_to(self.request.user).select_related(
            'branch', 'category', 'employee', 'reversal')


class ExpenseCreateView(RoleRequiredMixin, FormView):
    allowed_roles = User.EXPENSE_ROLES
    template_name = 'inventory/form.html'
    form_class = ExpenseForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['title'] = 'New expense'
        ctx['intro'] = ('Salaries and bonuses: choose "Salary/bonus" and the employee. The expense counts '
                        'at once; a mistake is reversed by an Owner or Manager with a reason.')
        return ctx

    def form_valid(self, form):
        d = form.cleaned_data
        try:
            expense = services.create_expense(
                user=self.request.user, branch=form.branch(), category=d['category'], amount=d['amount'],
                spent_on=d['spent_on'], method=d['method'], description=d['description'],
                employee=d['employee'])
        except services.ExpenseError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, f'Expense #{expense.pk} saved.')
        return redirect('expenses_detail', pk=expense.pk)


class ExpenseDetailView(RoleRequiredMixin, DetailView):
    allowed_roles = User.EXPENSE_ROLES
    template_name = 'expenses/detail.html'
    context_object_name = 'expense'

    def get_queryset(self):
        return Expense.objects.visible_to(self.request.user).select_related(
            'branch', 'category', 'created_by', 'employee')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        e, user = self.object, self.request.user
        place_ok = user.can_work_at_head_office() if e.branch is None else user.can_work_at_branch(e.branch)
        ctx['can_reverse'] = user.can_reverse and place_ok and not e.is_reversed
        ctx['reason_form'] = ReasonForm()
        return ctx


class ExpenseReverseView(RoleRequiredMixin, View):
    """POST only: reverse an expense entered by mistake (reason required)."""

    allowed_roles = User.REVERSAL_ROLES

    def post(self, request, pk):
        expense = get_object_or_404(Expense.objects.visible_to(request.user), pk=pk)
        form = ReasonForm(request.POST)
        if not form.is_valid():
            messages.error(request, 'A reason is required.')
            return redirect('expenses_detail', pk=expense.pk)
        try:
            services.reverse_expense(user=request.user, expense=expense, reason=form.cleaned_data['reason'])
        except services.ExpenseError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, f'Expense #{expense.pk} reversed.')
        return redirect('expenses_detail', pk=expense.pk)


class EmployeeListView(RoleRequiredMixin, ListView):
    allowed_roles = User.EXPENSE_ROLES
    template_name = 'expenses/employee_list.html'
    context_object_name = 'employees'

    def get_queryset(self):
        return Employee.objects.visible_to(self.request.user).select_related('branch')


class EmployeeFormMixin(RoleRequiredMixin):
    allowed_roles = User.EXPENSE_ROLES
    model = Employee
    form_class = EmployeeForm
    template_name = 'inventory/form.html'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        form.instance.branch = form.cleaned_data['place']
        services.check_can_manage_employee(self.request.user, form.instance.branch)
        form.save()
        messages.success(self.request, f'{form.instance} saved.')
        return redirect('employees_detail', pk=form.instance.pk)


class EmployeeCreateView(EmployeeFormMixin, CreateView):
    extra_context = {'title': 'New employee'}


class EmployeeUpdateView(EmployeeFormMixin, UpdateView):
    extra_context = {'title': 'Edit employee'}

    def get_queryset(self):
        return Employee.objects.visible_to(self.request.user)


class EmployeeDetailView(RoleRequiredMixin, DetailView):
    """An employee and every salary/bonus paid to them."""

    allowed_roles = User.EXPENSE_ROLES
    template_name = 'expenses/employee_detail.html'
    context_object_name = 'employee'

    def get_queryset(self):
        return Employee.objects.visible_to(self.request.user).select_related('branch')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['salaries'] = self.object.salaries.select_related('category', 'reversal')
        return ctx


class ClosingListView(RoleRequiredMixin, ListView):
    allowed_roles = User.CLOSING_ROLES
    template_name = 'expenses/closing_list.html'
    context_object_name = 'closings'
    paginate_by = 50

    def get_queryset(self):
        return CashClosing.objects.visible_to(self.request.user).select_related('branch', 'closed_by')


class ClosingCreateView(RoleRequiredMixin, FormView):
    """Pick the branch and day; the page shows what the system expects in
    the drawer; enter the counted cash and save once."""

    allowed_roles = User.CLOSING_ROLES
    template_name = 'expenses/closing_form.html'
    form_class = CashClosingForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        form = ctx['form']
        branch = form.fields['branch'].initial
        if form.is_bound and form.is_valid():
            branch = form.cleaned_data['branch']
        elif self.request.GET.get('branch'):
            branch = form.fields['branch'].queryset.filter(pk=self.request.GET['branch']).first()
        if branch is not None:
            ctx['branch'] = branch
            ctx['preview'] = services.cash_preview(branch, timezone.localdate())
        ctx['branches'] = form.fields['branch'].queryset
        return ctx

    def get_initial(self):
        return {'branch': self.request.GET.get('branch')} if self.request.GET.get('branch') else {}

    def form_valid(self, form):
        d = form.cleaned_data
        try:
            closing = services.close_cash(user=self.request.user, branch=d['branch'], date=d['date'],
                                          counted_cash=d['counted_cash'], opening_cash=d['opening_cash'],
                                          note=d['note'])
        except services.ExpenseError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, f'{closing.branch} closed for {closing.date:%d %b %Y}. '
                                       f'Difference: {closing.difference}.')
        return redirect('closing_detail', pk=closing.pk)


class ClosingDetailView(RoleRequiredMixin, DetailView):
    allowed_roles = User.CLOSING_ROLES
    template_name = 'expenses/closing_detail.html'
    context_object_name = 'closing'

    def get_queryset(self):
        return CashClosing.objects.visible_to(self.request.user).select_related('branch', 'closed_by')
