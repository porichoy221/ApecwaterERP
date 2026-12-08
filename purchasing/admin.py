from django.contrib import admin

from .models import (
    Purchase, PurchaseItem, PurchaseReversal, Supplier, SupplierLedgerEntry,
    SupplierPayment, SupplierPaymentReversal,
)


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ('name', 'phone', 'is_active')
    search_fields = ('name', 'phone')

    def has_delete_permission(self, request, obj=None):
        return False  # deactivate instead


class ReadOnlyAdmin(admin.ModelAdmin):
    """Financial records: viewable in the admin, changed only through
    `purchasing.services` (never edited or deleted)."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Purchase)
class PurchaseAdmin(ReadOnlyAdmin):
    list_display = ('pk', 'purchase_date', 'branch', 'supplier', 'total')
    list_filter = ('branch',)


for model in (PurchaseItem, PurchaseReversal, SupplierPayment, SupplierPaymentReversal, SupplierLedgerEntry):
    admin.site.register(model, ReadOnlyAdmin)
