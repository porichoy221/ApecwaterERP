from decimal import Decimal

from django import forms

from branches.models import Branch
from common.choices import PaymentMethod
from customers.models import Customer, normalize_phone
from inventory.models import Product
from .models import SaleReturn, SaleReturnItem
from .services import AMOUNT, PERCENT, Discount, Line, ReturnLine

MONEY = dict(max_digits=12, decimal_places=2)
DISCOUNT_KINDS = [(AMOUNT, 'Tk'), (PERCENT, '%')]


def limit_branches(field, user):
    branches = Branch.objects.visible_to(user).filter(is_active=True)
    field.queryset = branches
    if branches.count() == 1:
        field.initial = branches.first()


class SaleForm(forms.Form):
    branch = forms.ModelChoiceField(queryset=Branch.objects.none())
    customer_phone = forms.CharField(
        label='Customer phone', required=False, max_length=20,
        help_text="Leave empty for a walk-in sale (must be paid in full).")
    invoice_discount_kind = forms.ChoiceField(label='Invoice discount', choices=DISCOUNT_KINDS, required=False)
    invoice_discount_value = forms.DecimalField(label='Invoice discount value', min_value=Decimal('0'),
                                                required=False, **MONEY)
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        limit_branches(self.fields['branch'], user)

    def clean_customer_phone(self):
        phone = normalize_phone(self.cleaned_data['customer_phone'])
        if not phone:
            return None
        customer = Customer.objects.filter(phone=phone).first()
        if customer is None:
            raise forms.ValidationError('No customer with this phone. Add the customer first.')
        return customer

    def invoice_discount(self):
        value = self.cleaned_data.get('invoice_discount_value')
        if not value:
            return None
        return Discount(self.cleaned_data.get('invoice_discount_kind') or AMOUNT, value)


class SaleLineForm(forms.Form):
    product = forms.ModelChoiceField(queryset=Product.objects.filter(is_active=True), required=False)
    quantity = forms.DecimalField(min_value=Decimal('0.01'), required=False, **MONEY)
    unit_price = forms.DecimalField(min_value=Decimal('0'), required=False, **MONEY,
                                    help_text="Empty = normal selling price")
    discount_kind = forms.ChoiceField(choices=DISCOUNT_KINDS, required=False)
    discount_value = forms.DecimalField(min_value=Decimal('0'), required=False, **MONEY)
    is_free = forms.BooleanField(label='Free', required=False)

    def clean(self):
        cleaned = super().clean()
        if bool(cleaned.get('product')) != bool(cleaned.get('quantity')):
            raise forms.ValidationError('Fill in product and quantity, or leave the line empty.')
        return cleaned

    def as_line(self):
        d = self.cleaned_data
        if not d.get('product'):
            return None
        discount = Discount(d.get('discount_kind') or AMOUNT, d['discount_value']) if d.get('discount_value') else None
        return Line(d['product'], d['quantity'], d.get('unit_price'), discount, d.get('is_free', False))


class PaymentLineForm(forms.Form):
    method = forms.ChoiceField(choices=[('', '---')] + PaymentMethod.choices, required=False)
    amount = forms.DecimalField(min_value=Decimal('0.01'), required=False, **MONEY)

    def clean(self):
        cleaned = super().clean()
        if bool(cleaned.get('method')) != bool(cleaned.get('amount')):
            raise forms.ValidationError('Fill in method and amount, or leave the line empty.')
        return cleaned

    def as_payment(self):
        if not self.cleaned_data.get('method'):
            return None
        return self.cleaned_data['method'], self.cleaned_data['amount']


SaleLineFormSet = forms.formset_factory(SaleLineForm, extra=8)
PaymentLineFormSet = forms.formset_factory(PaymentLineForm, extra=3)


class ReceivePaymentForm(forms.Form):
    branch = forms.ModelChoiceField(queryset=Branch.objects.none(),
                                    help_text="Old dues can only be paid at the branch that owns them.")
    amount = forms.DecimalField(min_value=Decimal('0.01'), **MONEY)
    method = forms.ChoiceField(choices=PaymentMethod.choices)
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        limit_branches(self.fields['branch'], user)


# --- Returns (Stage 7) -------------------------------------------------------------

def customer_by_phone(value):
    """The customer with this phone, None if empty; error if unknown."""
    phone = normalize_phone(value)
    if not phone:
        return None
    customer = Customer.objects.filter(phone=phone).first()
    if customer is None:
        raise forms.ValidationError('No customer with this phone. Add the customer first.')
    return customer


class ReturnForm(forms.Form):
    settlement = forms.ChoiceField(label='Money', choices=SaleReturn.Settlement.choices,
                                   widget=forms.RadioSelect, initial=SaleReturn.Settlement.CREDIT)
    refund_method = forms.ChoiceField(label='Give back by', choices=[('', '---')] + PaymentMethod.choices,
                                      required=False, help_text="Only when giving the money back.")
    customer_phone = forms.CharField(
        label='Customer phone (walk-in sale kept as credit)', required=False, max_length=20,
        help_text="Only for a walk-in sale whose value is kept as credit: who keeps it.")
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}),
                           help_text="Why it came back (optional).")

    def clean_customer_phone(self):
        return customer_by_phone(self.cleaned_data['customer_phone'])


class ReturnLineForm(forms.Form):
    """One invoice line on the return page. `sale_item` is set by the view."""

    quantity = forms.DecimalField(label='Return quantity', min_value=Decimal('0.01'), required=False, **MONEY)
    condition = forms.ChoiceField(choices=SaleReturnItem.Condition.choices,
                                  initial=SaleReturnItem.Condition.RESTOCK)

    def as_line(self, sale_item):
        quantity = self.cleaned_data.get('quantity')
        if not quantity:
            return None
        return ReturnLine(sale_item, quantity, self.cleaned_data['condition'])


ReturnLineFormSet = forms.formset_factory(ReturnLineForm, extra=0)


class RejectReturnForm(forms.Form):
    reason = forms.CharField(widget=forms.Textarea(attrs={'rows': 2}), help_text="Required.")


class ReverseSaleForm(forms.Form):
    reason = forms.CharField(widget=forms.Textarea(attrs={'rows': 2}), help_text="Required: why the sale is cancelled.")
    settlement = forms.ChoiceField(label='Money', choices=SaleReturn.Settlement.choices, widget=forms.RadioSelect,
                                   initial=SaleReturn.Settlement.REFUND)
    refund_method = forms.ChoiceField(label='Give back by', choices=[('', '---')] + PaymentMethod.choices,
                                      required=False, help_text="Only when giving the money back.")
    customer_phone = forms.CharField(label='Customer phone (walk-in sale kept as credit)', required=False,
                                     max_length=20)

    def clean_customer_phone(self):
        return customer_by_phone(self.cleaned_data['customer_phone'])
