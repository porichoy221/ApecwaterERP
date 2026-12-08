from django.urls import path

from . import views

urlpatterns = [
    path('', views.DashboardView.as_view(), name='dashboard'),
    path('branches/', views.BranchListView.as_view(), name='branch_list'),
]
