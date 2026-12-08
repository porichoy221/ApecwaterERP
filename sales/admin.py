from django.contrib import admin

from .models import CustomerLedgerEntry, CustomerPayment, InvoiceCounter, PaymentAllocation, Sale, SaleItem


class ReadOnlyAdmin(admin.ModelAdmin):
    """Financial records: viewable, never added, changed or deleted here."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Sale)
class SaleAdmin(ReadOnlyAdmin):
    list_display = ('invoice_no', 'created_at', 'branch', 'customer', 'salesman', 'total')
    list_filter = ('branch',)
    search_fields = ('invoice_no', 'customer__phone')


for model in (SaleItem, CustomerPayment, PaymentAllocation, CustomerLedgerEntry, InvoiceCounter):
    admin.site.register(model, ReadOnlyAdmin)
