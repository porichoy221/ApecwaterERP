from django.urls import path

from . import views

urlpatterns = [
    path('', views.SalesReportView.as_view(), name='reports_sales'),
    path('profit/', views.ProfitReportView.as_view(), name='reports_profit'),
]
