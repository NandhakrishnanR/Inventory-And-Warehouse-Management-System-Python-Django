from django.urls import path
from apps.stock_counts.views import (
    PostCountAdjustmentsView,
    RecordCountQuantitiesView,
    StockCountListCreateView,
)

urlpatterns = [
    path('', StockCountListCreateView.as_view(), name='stock-counts-list-create'),
    path('<uuid:pk>/record-quantities', RecordCountQuantitiesView.as_view(), name='stock-counts-record'),
    path('<uuid:pk>/post-adjustments', PostCountAdjustmentsView.as_view(), name='stock-counts-post'),
]
