from django.urls import path
from apps.reports.views import (
    AuditLogListView,
    MarkNotificationReadView,
    NotificationListView,
    StockSummaryView,
    TriggerLowStockScanView,
    ValuationReportView,
)

urlpatterns = [
    path('stock-summary', StockSummaryView.as_view(), name='reports-stock-summary'),
    path('valuation', ValuationReportView.as_view(), name='reports-valuation'),
    path('audit-logs', AuditLogListView.as_view(), name='reports-audit-logs'),
    path('notifications', NotificationListView.as_view(), name='reports-notifications'),
    path('notifications/<uuid:pk>/read', MarkNotificationReadView.as_view(), name='reports-notification-read'),
    path('trigger-low-stock-scan', TriggerLowStockScanView.as_view(), name='reports-trigger-low-stock'),
]
