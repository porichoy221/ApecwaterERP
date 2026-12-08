from django.urls import path

from . import views

urlpatterns = [
    path('lookup/', views.CustomerLookupView.as_view(), name='customers_lookup'),
    path('', views.CustomerListView.as_view(), name='customers_list'),
    path('new/', views.CustomerCreateView.as_view(), name='customers_create'),
    path('<int:pk>/edit/', views.CustomerUpdateView.as_view(), name='customers_edit'),
]
