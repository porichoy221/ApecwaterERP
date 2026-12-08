from django.urls import path

from . import views

urlpatterns = [
    path('', views.BranchListView.as_view(), name='branch_list'),
]
