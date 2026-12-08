from decimal import Decimal

from django import forms
from django.utils import timezone

from branches.models import Branch
from common.choices import PaymentMethod
from .models import Employee, ExpenseCategory

MONEY = dict(max_digits=12, decimal_places=2)
HEAD_OFFICE = 'ho'


def place_choices(user):
    """The user's branches, plus Head Office for those allowed to use it."""
    choices = [(str(b.pk), b.name) for b in Branch.objects.visible_to(user).filter(is_active=True)]
    if user.can_work_at_head_office():
        choices.append((HEAD_OFFICE, 'Head Office'))
    return choices


class ExpenseForm(forms.Form):
    place = forms.ChoiceField(label='Branch')
    category = forms.ModelChoiceField(queryset=ExpenseCategory.objects.filter(is_active=True))
    amount = forms.DecimalField(min_value=Decimal('0.01'), **MONEY)
    spent_on = forms.DateField(label='Date', widget=forms.DateInput(attrs={'type': 'date'}))
    method = forms.ChoiceField(choices=PaymentMethod.choices)
    employee = forms.ModelChoiceField(queryset=Employee.objects.none(), required=False,
                                      help_text="Required for salary/bonus.")
    description = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['spent_on'].initial = timezone.localdate()
        self.fields['employee'].queryset = Employee.objects.visible_to(user).filter(is_active=True)
        self.fields['place'].choices = place_choices(user)

    def branch(self):
        """The chosen Branch, or None for Head Office."""
        value = self.cleaned_data['place']
        return None if value == HEAD_OFFICE else Branch.objects.get(pk=value)


class ReasonForm(forms.Form):
    reason = forms.CharField(widget=forms.Textarea(attrs={'rows': 2}), help_text="Required.")


class CashClosingForm(forms.Form):
    branch = forms.ModelChoiceField(queryset=Branch.objects.none())
    date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    counted_cash = forms.DecimalField(label='Cash counted in the drawer', min_value=Decimal('0'), **MONEY)
    opening_cash = forms.DecimalField(label='Opening cash (first closing only)', min_value=Decimal('0'),
                                      required=False, **MONEY,
                                      help_text="Only for the very first closing of a branch. Later closings "
                                                "start from the previous counted cash.")
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}),
                           help_text="Explain any difference.")

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        branches = Branch.objects.visible_to(user).filter(is_active=True)
        self.fields['branch'].queryset = branches
        if branches.count() == 1:
            self.fields['branch'].initial = branches.first()
        self.fields['date'].initial = timezone.localdate()


class EmployeeForm(forms.ModelForm):
    place = forms.ChoiceField(label='Branch')

    class Meta:
        model = Employee
        fields = ['name', 'phone', 'designation', 'monthly_salary', 'joined_on', 'is_active']
        widgets = {'joined_on': forms.DateInput(attrs={'type': 'date'})}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['place'].choices = place_choices(user)
        if self.instance.pk:
            self.fields['place'].initial = str(self.instance.branch_id) if self.instance.branch_id else HEAD_OFFICE
        self.order_fields(['name', 'place'])

    def clean_place(self):
        value = self.cleaned_data['place']
        return None if value == HEAD_OFFICE else Branch.objects.get(pk=value)
