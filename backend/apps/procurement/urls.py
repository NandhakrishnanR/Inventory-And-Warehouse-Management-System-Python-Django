from django.urls import path
from apps.procurement.views import (
    DepartmentListView,
    OrderListCreateView,
    RequisitionListCreateView,
    SubmitRequisitionView,
    SupplierListView,
)

urlpatterns = [
    path('suppliers', SupplierListView.as_view(), name='procurement-suppliers'),
    path('departments', DepartmentListView.as_view(), name='procurement-departments'),
    path('requisitions', RequisitionListCreateView.as_view(), name='procurement-requisitions'),
    path('requisitions/<uuid:pk>/submit', SubmitRequisitionView.as_view(), name='procurement-requisition-submit'),
    path('orders', OrderListCreateView.as_view(), name='procurement-orders'),
]
