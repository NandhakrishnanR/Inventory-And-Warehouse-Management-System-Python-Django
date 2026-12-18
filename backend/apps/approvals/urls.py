from django.urls import path
from apps.approvals.views import (
    ApprovalApproveView,
    ApprovalInboxView,
    ApprovalRejectView,
    ApprovalReturnView,
)

urlpatterns = [
    path('inbox', ApprovalInboxView.as_view(), name='approvals-inbox'),
    path('<uuid:pk>/approve', ApprovalApproveView.as_view(), name='approvals-approve'),
    path('<uuid:pk>/reject', ApprovalRejectView.as_view(), name='approvals-reject'),
    path('<uuid:pk>/return', ApprovalReturnView.as_view(), name='approvals-return'),
]
