from django.urls import path
from apps.inventory.views import (
    DirectReceiptView,
    StockBalanceListView,
    StockIssueListCreateView,
    StockMovementListView,
)

urlpatterns = [
    path('balances', StockBalanceListView.as_view(), name='inventory-balances'),
    path('movements', StockMovementListView.as_view(), name='inventory-movements'),
    path('ledger', StockMovementListView.as_view(), name='inventory-ledger'),
    path('direct-receipt', DirectReceiptView.as_view(), name='inventory-direct-receipt'),
    path('issues', StockIssueListCreateView.as_view(), name='inventory-issues'),
]
