from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm

from .models import User


class AppUserChangeForm(UserChangeForm):
    """Admin edit form with one extra check on extra branches."""

    class Meta(UserChangeForm.Meta):
        model = User
        fields = '__all__'

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get('role')
        extra = cleaned.get('extra_branches')
        if extra and role != User.Role.MANAGER:
            raise forms.ValidationError(
                "Only a Manager can have extra branches. Clear 'Extra branches' or change the role."
            )
        return cleaned


@admin.register(User)
class AppUserAdmin(UserAdmin):
    form = AppUserChangeForm
    list_display = ('username', 'get_full_name', 'role', 'branch', 'is_active')
    list_filter = ('role', 'branch', 'is_active')
    filter_horizontal = UserAdmin.filter_horizontal + ('extra_branches',)
    fieldsets = UserAdmin.fieldsets + (('Business', {'fields': ('role', 'branch', 'extra_branches')}),)
    add_fieldsets = UserAdmin.add_fieldsets + (('Business', {'fields': ('role', 'branch')}),)
