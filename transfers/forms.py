from decimal import Decimal

from django import forms

from branches.models import Branch
from inventory.models import Product

from .models import StockTransfer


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


class StatusChangeForm(forms.Form):
    """Change a transfer's status (D-33). The choices depend on the user and
    the transfer (`services.allowed_statuses`)."""

    status = forms.ChoiceField(label='New status', widget=forms.RadioSelect)
    reason = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}),
                             help_text="Required, except for \"Received\" on a transfer in transit.")

    def __init__(self, *args, transfer, statuses, **kwargs):
        super().__init__(*args, **kwargs)
        self.transfer = transfer
        labels = dict(StockTransfer.Status.choices)
        labels[StockTransfer.Status.PENDING] = 'In transit again (undo the last decision)'
        self.fields['status'].choices = [(s, labels[s]) for s in statuses]

    def clean(self):
        cleaned = super().clean()
        status, reason = cleaned.get('status'), (cleaned.get('reason') or '').strip()
        simple_receive = self.transfer.is_pending and status == StockTransfer.Status.RECEIVED
        if status and not simple_receive and not reason:
            self.add_error('reason', 'Say why. This change is kept in the history and the audit log.')
        return cleaned
