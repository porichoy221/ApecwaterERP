from django.contrib import admin

from .models import Category, Product, Stock, StockMovement


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('name',)

    def has_delete_permission(self, request, obj=None):
        return False  # deactivate instead


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'category', 'unit', 'selling_price', 'is_active')
    list_filter = ('category', 'is_active')
    search_fields = ('code', 'name', 'model_name')

    def has_delete_permission(self, request, obj=None):
        return False  # deactivate instead


class ReadOnlyAdmin(admin.ModelAdmin):
    """Stock and its history are changed only through the inventory pages
    (which use `inventory.services`), never by hand in the admin."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Stock)
class StockAdmin(ReadOnlyAdmin):
    list_display = ('branch', 'product', 'quantity', 'updated_at')
    list_filter = ('branch',)
    search_fields = ('product__code', 'product__name')


@admin.register(StockMovement)
class StockMovementAdmin(ReadOnlyAdmin):
    list_display = ('created_at', 'branch', 'product', 'movement_type', 'quantity_change',
                    'quantity_after', 'created_by')
    list_filter = ('branch', 'movement_type')
    search_fields = ('product__code', 'product__name', 'reason')
