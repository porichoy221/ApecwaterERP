from decimal import Decimal

from django import forms
from django.utils import timezone

from branches.models import Branch
from inventory.models import Product
from .services import find_or_create_supplier
from .models import PaymentMethod, Supplier

MONEY = dict(max_digits=12, decimal_places=2)


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ['name', 'phone', 'email', 'address', 'is_active']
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
    supplier = forms.ModelChoiceField(queryset=Supplier.objects.filter(is_active=True), required=False,
                                      help_text="Choose a supplier from the list, or type a new one below.")
    new_supplier_name = forms.CharField(label='New supplier name', max_length=150, required=False,
                                        help_text="Added to the supplier list when you click \"Save purchase\".")
    new_supplier_phone = forms.CharField(label='Phone', max_length=30, required=False)
    new_supplier_email = forms.EmailField(label='Email (optional)', required=False)
    bill_no = forms.CharField(label='Supplier bill no.', max_length=50, required=False)
    purchase_date = forms.DateField(initial=timezone.localdate, widget=forms.DateInput(attrs={'type': 'date'}))
    paid_amount = forms.DecimalField(label='Paid now', min_value=Decimal('0'), required=False, **MONEY,
                                     help_text="Leave empty if nothing is paid now.")
    payment_method = forms.ChoiceField(choices=[('', '---')] + PaymentMethod.choices, required=False)
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_branches(user)

    SUPPLIER_FIELDS = ('supplier', 'new_supplier_name', 'new_supplier_phone', 'new_supplier_email')

    def clean(self):
        cleaned = super().clean()
        name = (cleaned.get('new_supplier_name') or '').strip()
        if cleaned.get('supplier') and name:
            self.add_error('new_supplier_name', 'Choose a supplier from the list or type a new one, not both.')
        elif not cleaned.get('supplier') and not name and 'supplier' not in self.errors:
            self.add_error('supplier', 'Choose a supplier, or type the name of a new one.')
        if cleaned.get('paid_amount') and not cleaned.get('payment_method'):
            self.add_error('payment_method', 'Choose how the payment was made.')
        return cleaned


    def get_supplier(self, user):
        """The chosen supplier, or the typed one (found by name or added now;
        call inside the purchase's transaction)."""
        d = self.cleaned_data
        if d.get('supplier'):
            return d['supplier']
        supplier, self.supplier_created = find_or_create_supplier(
            user=user, name=d['new_supplier_name'], phone=d['new_supplier_phone'], email=d['new_supplier_email'])
        return supplier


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
