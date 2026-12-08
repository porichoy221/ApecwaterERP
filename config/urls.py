from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/', include('django.contrib.auth.urls')),  # login / logout / password change
    path('branches/', include('branches.urls')),
    path('inventory/', include('inventory.urls')),
    path('purchases/', include('purchasing.urls')),
    path('transfers/', include('transfers.urls')),
    path('customers/', include('customers.urls')),
    path('sales/', include('sales.urls')),
    path('expenses/', include('expenses.urls')),
    path('reports/', include('reports.urls')),
    path('audit/', include('audit.urls')),
    path('', include('dashboard.urls')),
]
