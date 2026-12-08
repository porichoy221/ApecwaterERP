from django.urls import path

from . import views

urlpatterns = [
    path('products/', views.ProductListView.as_view(), name='inventory_products'),
    path('products/new/', views.ProductCreateView.as_view(), name='inventory_product_create'),
    path('products/<int:pk>/edit/', views.ProductUpdateView.as_view(), name='inventory_product_edit'),
    path('categories/', views.CategoryListView.as_view(), name='inventory_categories'),
    path('categories/new/', views.CategoryCreateView.as_view(), name='inventory_category_create'),
    path('categories/<int:pk>/edit/', views.CategoryUpdateView.as_view(), name='inventory_category_edit'),
    path('stock/', views.StockListView.as_view(), name='inventory_stock'),
    path('movements/', views.MovementListView.as_view(), name='inventory_movements'),
    path('opening/', views.OpeningStockView.as_view(), name='inventory_opening'),
    path('adjust/', views.AdjustmentView.as_view(), name='inventory_adjust'),
]
