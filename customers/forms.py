from django import forms

from .models import Customer


class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = ['name', 'phone', 'address', 'is_active']
        widgets = {'address': forms.Textarea(attrs={'rows': 2})}
