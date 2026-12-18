from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from django.utils import timezone
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.reports.views import AuditLogListView
from apps.warehouse.views import (
    CompanyDetailView,
    CompanyListCreateView,
    CompanyToggleStatusView,
)


class HealthCheckView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({
            'status': 'UP',
            'timestamp': timezone.now().isoformat(),
            'service': 'Enterprise Inventory & Warehouse Management API (Django + DRF + Celery)',
            'environment': 'development' if settings.DEBUG else 'production',
        })


urlpatterns = [
    path('admin/', admin.site.urls),
    path('health', HealthCheckView.as_view(), name='health'),
    path('api/health', HealthCheckView.as_view(), name='api-health'),

    # OpenAPI / Swagger Docs
    path('api/schema', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),

    # Dedicated /api/companies alias
    path('api/companies', CompanyListCreateView.as_view(), name='companies-list-create'),
    path('api/companies/<uuid:pk>', CompanyDetailView.as_view(), name='companies-detail'),
    path('api/companies/<uuid:pk>/toggle-status', CompanyToggleStatusView.as_view(), name='companies-toggle'),

    # Modular ERP Endpoints
    path('api/auth/', include('apps.accounts.urls')),
    path('api/warehouses/', include('apps.warehouse.urls')),
    path('api/warehouses', include('apps.warehouse.urls')),
    path('api/products/', include('apps.products.urls')),
    path('api/products', include('apps.products.urls')),
    path('api/procurement/', include('apps.procurement.urls')),
    path('api/approvals/', include('apps.approvals.urls')),
    path('api/receiving/', include('apps.receiving.urls')),
    path('api/inventory/', include('apps.inventory.urls')),
    path('api/transfers/', include('apps.transfers.urls')),
    path('api/transfers', include('apps.transfers.urls')),
    path('api/stock-counts/', include('apps.stock_counts.urls')),
    path('api/stock-counts', include('apps.stock_counts.urls')),
    path('api/reports/', include('apps.reports.urls')),
    path('api/audit-logs', AuditLogListView.as_view(), name='audit-logs-alias'),
    path('api/audit', AuditLogListView.as_view(), name='audit-alias'),
]
