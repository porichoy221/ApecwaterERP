from django.urls import path

from . import views

urlpatterns = [
    path('', views.TransferListView.as_view(), name='transfers_list'),
    path('new/', views.TransferCreateView.as_view(), name='transfers_create'),
    path('<int:pk>/', views.TransferDetailView.as_view(), name='transfers_detail'),
    path('<int:pk>/receive/', views.TransferReceiveView.as_view(), name='transfers_receive'),
    path('<int:pk>/reject/', views.TransferRejectView.as_view(), name='transfers_reject'),
    path('<int:pk>/cancel/', views.TransferCancelView.as_view(), name='transfers_cancel'),
    path('<int:pk>/status/', views.TransferStatusView.as_view(), name='transfers_status'),
]
