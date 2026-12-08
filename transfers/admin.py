from django.contrib import admin

from .models import StockTransfer, StockTransferItem


class ReadOnlyAdmin(admin.ModelAdmin):
    """Transfers change only through `transfers.services` (stock must move
    with them), never by hand in the admin."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StockTransfer)
class StockTransferAdmin(ReadOnlyAdmin):
    list_display = ('pk', 'created_at', 'from_branch', 'to_branch', 'status')
    list_filter = ('status', 'from_branch', 'to_branch')


admin.site.register(StockTransferItem, ReadOnlyAdmin)
