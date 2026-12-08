from django.urls import path

from . import views

urlpatterns = [
    path('', views.SaleListView.as_view(), name='sales_list'),
    path('new/', views.SaleCreateView.as_view(), name='sales_create'),
    path('<int:pk>/', views.SaleDetailView.as_view(), name='sales_detail'),
    path('<int:pk>/receipt/<str:copy>/', views.SaleReceiptView.as_view(), name='sales_receipt'),
    path('payments/<int:pk>/receipt/<str:copy>/', views.PaymentReceiptView.as_view(),
         name='sales_payment_receipt'),
    path('<int:pk>/return/', views.ReturnCreateView.as_view(), name='sales_return_create'),
    path('returns/', views.ReturnListView.as_view(), name='sales_returns'),
    path('returns/new/', views.ReturnStartView.as_view(), name='sales_return_start'),
    path('returns/<int:pk>/', views.ReturnDetailView.as_view(), name='sales_return_detail'),
    path('returns/<int:pk>/<str:action>/', views.ReturnDecideView.as_view(), name='sales_return_decide'),
    path('returns/<int:pk>/receipt/<str:copy>/', views.ReturnReceiptView.as_view(), name='sales_return_receipt'),
    path('<int:pk>/reverse/', views.SaleReverseView.as_view(), name='sales_reverse'),
    path('payments/<int:pk>/reverse/', views.PaymentReverseView.as_view(), name='sales_payment_reverse'),
    path('customers/<int:pk>/', views.CustomerAccountView.as_view(), name='sales_customer_account'),
    path('customers/<int:pk>/pay/', views.ReceivePaymentView.as_view(), name='sales_receive_payment'),
]
