from django.urls import path

from . import views

urlpatterns = [
    path('', views.SaleListView.as_view(), name='sales_list'),
    path('new/', views.SaleCreateView.as_view(), name='sales_create'),
    path('<int:pk>/', views.SaleDetailView.as_view(), name='sales_detail'),
    path('<int:pk>/receipt/<str:copy>/', views.SaleReceiptView.as_view(), name='sales_receipt'),
    path('customers/<int:pk>/', views.CustomerAccountView.as_view(), name='sales_customer_account'),
    path('customers/<int:pk>/pay/', views.ReceivePaymentView.as_view(), name='sales_receive_payment'),
]
