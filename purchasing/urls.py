from django.urls import path

from . import views

urlpatterns = [
    path('suppliers/', views.SupplierListView.as_view(), name='purchasing_suppliers'),
    path('suppliers/new/', views.SupplierCreateView.as_view(), name='purchasing_supplier_create'),
    path('suppliers/<int:pk>/', views.SupplierDetailView.as_view(), name='purchasing_supplier'),
    path('suppliers/<int:pk>/edit/', views.SupplierUpdateView.as_view(), name='purchasing_supplier_edit'),
    path('suppliers/<int:pk>/pay/', views.SupplierPaymentView.as_view(), name='purchasing_pay'),
    path('payments/<int:pk>/reverse/', views.PaymentReverseView.as_view(), name='purchasing_payment_reverse'),
    path('', views.PurchaseListView.as_view(), name='purchasing_purchases'),
    path('new/', views.PurchaseCreateView.as_view(), name='purchasing_purchase_create'),
    path('<int:pk>/', views.PurchaseDetailView.as_view(), name='purchasing_purchase'),
    path('<int:pk>/reverse/', views.PurchaseReverseView.as_view(), name='purchasing_purchase_reverse'),
]
