from decimal import Decimal

from django import forms

from branches.models import Branch
from .models import Category, Product


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ['name', 'is_active']


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ['code', 'name', 'category', 'model_name', 'unit',
                  'buying_price', 'selling_price', 'min_price', 'is_active']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # New products go into active categories only; an existing product
        # keeps its current category in the list even if it was deactivated.
        current = self.instance.category_id if self.instance.pk else None
        self.fields['category'].queryset = Category.objects.filter(is_active=True) | \
            Category.objects.filter(pk=current)

    def clean(self):
        cleaned = super().clean()
        selling, minimum = cleaned.get('selling_price'), cleaned.get('min_price')
        if selling is not None and minimum is not None and minimum > selling:
            self.add_error('min_price', 'The minimum price cannot be higher than the selling price.')
        return cleaned


class StockChangeForm(forms.Form):
    """Shared part of the opening-stock and adjustment forms: the branch list
    only shows branches this user may change."""

    branch = forms.ModelChoiceField(queryset=Branch.objects.none())
    product = forms.ModelChoiceField(queryset=Product.objects.filter(is_active=True))

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        branches = Branch.objects.visible_to(user).filter(is_active=True)
        self.fields['branch'].queryset = branches
        if branches.count() == 1:
            self.fields['branch'].initial = branches.first()


class OpeningStockForm(StockChangeForm):
    quantity = forms.DecimalField(min_value=Decimal('0.01'), max_digits=12, decimal_places=2,
                                  help_text="What the branch has today. Decimals only for metre/litre products.")
    note = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}),
                           help_text="Optional, e.g. 'counted on 1 Jan'.")


class AdjustmentForm(StockChangeForm):
    ADD, REMOVE = 'add', 'remove'
    direction = forms.ChoiceField(choices=[(ADD, 'Add to stock'), (REMOVE, 'Remove from stock')])
    quantity = forms.DecimalField(min_value=Decimal('0.01'), max_digits=12, decimal_places=2,
                                  help_text="Decimals only for metre/litre products.")
    reason = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}),
                             help_text="Required. Say what happened, e.g. 'damaged in storage'.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Adjusting an inactive product down (e.g. writing it off) is allowed.
        self.fields['product'].queryset = Product.objects.all()

    def signed_change(self):
        qty = self.cleaned_data['quantity']
        return qty if self.cleaned_data['direction'] == self.ADD else -qty
