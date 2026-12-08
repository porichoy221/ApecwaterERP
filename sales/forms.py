from decimal import Decimal

from django import forms

from branches.models import Branch
from common.choices import PaymentMethod
from customers.models import Customer, normalize_phone
from customers.services import find_or_create_customer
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
        help_text="Leave phone and name empty for a walk-in sale (must be paid in full).",
        widget=forms.TextInput(attrs={'inputmode': 'tel', 'autocomplete': 'off'}))
    customer_name = forms.CharField(label='Customer name', required=False, max_length=150,
                                    help_text="Needed for a new customer; added when the sale is saved.")
    customer_email = forms.EmailField(label='Email (optional)', required=False)
    invoice_discount_kind = forms.ChoiceField(label='Invoice discount', choices=DISCOUNT_KINDS, required=False)
    invoice_discount_value = forms.DecimalField(label='Invoice discount value', min_value=Decimal('0'),
                                                required=False, **MONEY)
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        limit_branches(self.fields['branch'], user)

    def clean_customer_phone(self):
        return normalize_phone(self.cleaned_data['customer_phone'])

    def clean(self):
        cleaned = super().clean()
        phone, name = cleaned.get('customer_phone'), (cleaned.get('customer_name') or '').strip()
        if not phone and (name or cleaned.get('customer_email')):
            self.add_error('customer_phone', 'Type the phone number too, so the customer can be found next time.')
        elif phone and not Customer.objects.filter(phone=phone).exists() and not name:
            self.add_error('customer_name', 'This phone is not in the customer list. Type the name to add the customer.')
        return cleaned

    def customer(self, user):
        """The customer of this sale: None (walk-in), the existing one for
        the phone, or a new one (added now; call inside the sale's transaction)."""
        phone = self.cleaned_data.get('customer_phone')
        if not phone:
            return None
        customer, self.customer_created = find_or_create_customer(
            user=user, phone=phone, name=self.cleaned_data.get('customer_name'),
            email=self.cleaned_data.get('customer_email'))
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


EXCHANGE = 'exchange'


class ReturnForm(forms.Form):
    """What happens to the value of the returned items. "Exchange" keeps it
    as credit and then opens a new sale for the other items (D-32)."""

    settlement = forms.ChoiceField(
        label='What does the customer want?', widget=forms.RadioSelect, initial=EXCHANGE,
        choices=[(EXCHANGE, 'Exchange for other items (the value pays for the new items)'),
                 (SaleReturn.Settlement.REFUND, 'Give the money back'),
                 (SaleReturn.Settlement.CREDIT, 'Keep as credit for later (pays dues, then advance)')])
    refund_method = forms.ChoiceField(label='Give back by', choices=[('', '---')] + PaymentMethod.choices,
                                      required=False, help_text="Only when giving the money back.")
    customer_phone = forms.CharField(
        label='Customer phone', required=False, max_length=20,
        help_text="Walk-in sale with exchange or credit: who gets the value. A new phone adds the customer.")
    customer_name = forms.CharField(label='Customer name', required=False, max_length=150,
                                    help_text="Needed only for a new customer.")
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}),
                           help_text="Why it came back (optional).")

    def clean_customer_phone(self):
        return normalize_phone(self.cleaned_data['customer_phone'])

    def is_exchange(self):
        return self.cleaned_data['settlement'] == EXCHANGE

    def money_settlement(self):
        """The saved settlement: an exchange is kept as credit."""
        return SaleReturn.Settlement.CREDIT if self.is_exchange() else self.cleaned_data['settlement']

    def walk_in_customer(self, user):
        """For a walk-in sale: the customer typed (found or added now), or None."""
        phone = self.cleaned_data.get('customer_phone')
        if not phone:
            return None
        customer, _ = find_or_create_customer(user=user, phone=phone, name=self.cleaned_data.get('customer_name'))
        return customer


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
