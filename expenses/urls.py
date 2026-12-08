from django.urls import path

from . import views

urlpatterns = [
    path('', views.ExpenseListView.as_view(), name='expenses_list'),
    path('new/', views.ExpenseCreateView.as_view(), name='expenses_create'),
    path('<int:pk>/', views.ExpenseDetailView.as_view(), name='expenses_detail'),
    path('<int:pk>/reverse/', views.ExpenseReverseView.as_view(), name='expenses_reverse'),
    path('employees/', views.EmployeeListView.as_view(), name='employees_list'),
    path('employees/new/', views.EmployeeCreateView.as_view(), name='employees_create'),
    path('employees/<int:pk>/', views.EmployeeDetailView.as_view(), name='employees_detail'),
    path('employees/<int:pk>/edit/', views.EmployeeUpdateView.as_view(), name='employees_edit'),
    path('closing/', views.ClosingListView.as_view(), name='closing_list'),
    path('closing/new/', views.ClosingCreateView.as_view(), name='closing_create'),
    path('closing/<int:pk>/', views.ClosingDetailView.as_view(), name='closing_detail'),
]
