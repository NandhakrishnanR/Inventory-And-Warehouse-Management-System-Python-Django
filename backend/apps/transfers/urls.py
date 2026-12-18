from django.urls import path
from apps.transfers.views import (
    DispatchTransferView,
    ReceiveTransferView,
    TransferListCreateView,
)

urlpatterns = [
    path('', TransferListCreateView.as_view(), name='transfer-list-create'),
    path('<uuid:pk>/dispatch', DispatchTransferView.as_view(), name='transfer-dispatch'),
    path('<uuid:pk>/receive', ReceiveTransferView.as_view(), name='transfer-receive'),
]
