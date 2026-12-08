from decimal import Decimal

from django import forms
from django.utils import timezone

from branches.models import Branch
from inventory.models import Product
from .models import PaymentMethod, Supplier

MONEY = dict(max_digits=12, decimal_places=2)


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ['name', 'phone', 'address', 'is_active']
        widgets = {'address': forms.Textarea(attrs={'rows': 2})}


class BranchChoiceMixin:
    """Limit the branch list to active branches this user works at."""

    def limit_branches(self, user):
        branches = Branch.objects.visible_to(user).filter(is_active=True)
        self.fields['branch'].queryset = branches
        if branches.count() == 1:
            self.fields['branch'].initial = branches.first()


class PurchaseForm(BranchChoiceMixin, forms.Form):
    branch = forms.ModelChoiceField(queryset=Branch.objects.none(), help_text="Branch that received the goods.")
    supplier = forms.ModelChoiceField(queryset=Supplier.objects.filter(is_active=True))
    bill_no = forms.CharField(label='Supplier bill no.', max_length=50, required=False)
    purchase_date = forms.DateField(initial=timezone.localdate, widget=forms.DateInput(attrs={'type': 'date'}))
    paid_amount = forms.DecimalField(label='Paid now', min_value=Decimal('0'), required=False, **MONEY,
                                     help_text="Leave empty if nothing is paid now.")
    payment_method = forms.ChoiceField(choices=[('', '---')] + PaymentMethod.choices, required=False)
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_branches(user)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('paid_amount') and not cleaned.get('payment_method'):
            self.add_error('payment_method', 'Choose how the payment was made.')
        return cleaned


class PurchaseItemForm(forms.Form):
    product = forms.ModelChoiceField(queryset=Product.objects.filter(is_active=True), required=False)
    quantity = forms.DecimalField(min_value=Decimal('0.01'), required=False, **MONEY)
    unit_cost = forms.DecimalField(min_value=Decimal('0'), required=False, **MONEY)

    def clean(self):
        cleaned = super().clean()
        values = [cleaned.get('product'), cleaned.get('quantity'), cleaned.get('unit_cost')]
        if any(v not in (None, '') for v in values) and any(v in (None, '') for v in values):
            raise forms.ValidationError('Fill in product, quantity and unit cost, or leave the whole line empty.')
        return cleaned

    def as_item(self):
        """(product, quantity, unit_cost), or None for an empty line."""
        if not self.cleaned_data.get('product'):
            return None
        d = self.cleaned_data
        return d['product'], d['quantity'], d['unit_cost']


PurchaseItemFormSet = forms.formset_factory(PurchaseItemForm, extra=8)


class SupplierPaymentForm(BranchChoiceMixin, forms.Form):
    branch = forms.ModelChoiceField(queryset=Branch.objects.none(), help_text="Branch whose money is paid out.")
    amount = forms.DecimalField(min_value=Decimal('0.01'), **MONEY)
    method = forms.ChoiceField(choices=PaymentMethod.choices)
    paid_on = forms.DateField(initial=timezone.localdate, widget=forms.DateInput(attrs={'type': 'date'}))
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_branches(user)


class ReversalForm(forms.Form):
    reason = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}),
                             help_text="Required. Kept in the records forever.")
