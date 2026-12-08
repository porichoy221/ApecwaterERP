from decimal import Decimal

from django import forms

from branches.models import Branch
from inventory.models import Product


class TransferForm(forms.Form):
    from_branch = forms.ModelChoiceField(queryset=Branch.objects.none(), label='From branch')
    to_branch = forms.ModelChoiceField(queryset=Branch.objects.filter(is_active=True), label='To branch')
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        mine = Branch.objects.visible_to(user).filter(is_active=True)
        self.fields['from_branch'].queryset = mine
        if mine.count() == 1:
            self.fields['from_branch'].initial = mine.first()

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('from_branch') and cleaned.get('from_branch') == cleaned.get('to_branch'):
            self.add_error('to_branch', 'Choose a different branch.')
        return cleaned


class TransferItemForm(forms.Form):
    product = forms.ModelChoiceField(queryset=Product.objects.all(), required=False)
    quantity = forms.DecimalField(min_value=Decimal('0.01'), max_digits=12, decimal_places=2, required=False)

    def clean(self):
        cleaned = super().clean()
        if bool(cleaned.get('product')) != bool(cleaned.get('quantity')):
            raise forms.ValidationError('Fill in both product and quantity, or leave the line empty.')
        return cleaned

    def as_item(self):
        if not self.cleaned_data.get('product'):
            return None
        return self.cleaned_data['product'], self.cleaned_data['quantity']


TransferItemFormSet = forms.formset_factory(TransferItemForm, extra=8)


class ReasonForm(forms.Form):
    reason = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}),
                             help_text="Required. Kept in the records forever.")
