from django.urls import path
from apps.receiving.views import (
    ConfirmPutawayView,
    GoodsReceiptListCreateView,
    PutawayTaskListView,
)

urlpatterns = [
    path('goods-receipts', GoodsReceiptListCreateView.as_view(), name='receiving-grns'),
    path('putaway-tasks', PutawayTaskListView.as_view(), name='receiving-putaway-tasks'),
    path('putaway-tasks/<uuid:pk>/confirm', ConfirmPutawayView.as_view(), name='receiving-putaway-confirm'),
]
