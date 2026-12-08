from django.contrib import admin

from .models import Branch


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'is_head', 'phone', 'is_active')
    list_filter = ('is_head', 'is_active')
