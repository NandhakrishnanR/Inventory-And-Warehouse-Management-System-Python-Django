from django.db import transaction
from django.db.models import Q
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from config.responses import error_response, success_response
from apps.accounts.permissions import get_user_roles
from apps.approvals.models import ApprovalAction, ApprovalInstance
from apps.procurement.models import PurchaseOrder, PurchaseRequisition
from apps.reports.tasks import create_notification, log_audit, notify_users_by_role
from apps.transfers.models import StockTransfer


def _check_approval_auth(instance, user):
    roles = get_user_roles(user)
    if 'ADMIN' in roles or user.is_superuser:
        return True
    if instance.current_step and instance.current_step.approver_role in roles:
        return True
    if instance.document_type == 'PURCHASE_REQUISITION' and 'FINANCE_APPROVER' in roles:
        return True
    return False


class ApprovalInboxView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        roles = get_user_roles(request.user)
        is_admin = 'ADMIN' in roles or request.user.is_superuser
        is_fin = 'FINANCE_APPROVER' in roles
        is_auditor = 'AUDITOR' in roles
        scope = request.query_params.get('scope', 'assigned')

        qs = ApprovalInstance.objects.select_related('workflow', 'current_step', 'initiated_by').prefetch_related(
            'actions__actor', 'actions__step'
        )

        if scope == 'submitted':
            qs = qs.filter(initiated_by=request.user)
        elif scope == 'history':
            qs = qs.filter(status__in=['APPROVED', 'REJECTED', 'RETURNED'])
            if not (is_admin or is_fin or is_auditor):
                qs = qs.filter(Q(initiated_by=request.user) | Q(actions__actor=request.user)).distinct()
        elif scope == 'all' and (is_admin or is_fin or is_auditor):
            pass
        else:
            qs = qs.filter(status='PENDING')
            if not is_admin:
                if is_fin:
                    qs = qs.filter(Q(current_step__approver_role__in=roles) | Q(document_type='PURCHASE_REQUISITION'))
                else:
                    qs = qs.filter(current_step__approver_role__in=roles)

        enriched = []
        for inst in qs.order_by('-created_at'):
            doc = None
            if inst.document_type == 'PURCHASE_REQUISITION':
                pr = PurchaseRequisition.objects.select_related('department').prefetch_related('items__product').filter(id=inst.document_id).first()
                if pr:
                    doc = {
                        'id': str(pr.id),
                        'prNumber': pr.pr_number,
                        'status': pr.status,
                        'justification': pr.justification,
                        'totalEstimatedCost': pr.total_estimated_cost,
                        'department': {'id': str(pr.department.id), 'name': pr.department.name},
                        'items': [
                            {
                                'id': str(i.id),
                                'quantity': i.quantity,
                                'estimatedUnitCost': i.estimated_unit_cost,
                                'estimatedTotalCost': i.estimated_total_cost,
                                'product': {'id': str(i.product.id), 'sku': i.product.sku, 'name': i.product.name},
                            }
                            for i in pr.items.all()
                        ],
                    }
            elif inst.document_type == 'PURCHASE_ORDER':
                po = PurchaseOrder.objects.select_related('supplier').prefetch_related('items__product').filter(id=inst.document_id).first()
                if po:
                    doc = {
                        'id': str(po.id),
                        'poNumber': po.po_number,
                        'status': po.status,
                        'totalAmount': po.total_amount,
                        'supplier': {'id': str(po.supplier.id), 'name': po.supplier.name},
                    }
            elif inst.document_type == 'STOCK_TRANSFER':
                trf = StockTransfer.objects.select_related('source_warehouse', 'dest_warehouse').filter(id=inst.document_id).first()
                if trf:
                    doc = {
                        'id': str(trf.id),
                        'transferNumber': trf.transfer_number,
                        'status': trf.status,
                        'sourceWarehouse': {'name': trf.source_warehouse.name},
                        'destWarehouse': {'name': trf.dest_warehouse.name},
                    }

            enriched.append({
                'id': str(inst.id),
                'documentType': inst.document_type,
                'documentId': str(inst.document_id),
                'status': inst.status,
                'createdAt': inst.created_at.isoformat(),
                'workflow': {'id': str(inst.workflow.id), 'name': inst.workflow.name},
                'currentStep': {
                    'id': str(inst.current_step.id),
                    'stepOrder': inst.current_step.step_order,
                    'stepName': inst.current_step.step_name,
                    'approverRole': inst.current_step.approver_role,
                } if inst.current_step else None,
                'initiatedBy': {
                    'id': str(inst.initiated_by.id),
                    'username': inst.initiated_by.username,
                    'email': inst.initiated_by.email,
                },
                'actions': [
                    {
                        'id': str(a.id),
                        'action': a.action,
                        'comments': a.comments,
                        'actionDate': a.action_date.isoformat(),
                        'actor': {'id': str(a.actor.id), 'username': a.actor.username},
                        'step': {'stepName': a.step.step_name} if a.step else None,
                    }
                    for a in inst.actions.all()
                ],
                'document': doc,
            })

        return success_response(data=enriched)


class ApprovalApproveView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        comments = request.data.get('comments') or ''
        instance = (
            ApprovalInstance.objects.select_related('workflow', 'current_step')
            .prefetch_related('workflow__steps')
            .filter(id=pk)
            .first()
        )
        if not instance or instance.status != 'PENDING':
            return error_response('Invalid or non-pending approval instance', status.HTTP_400_BAD_REQUEST)

        roles = get_user_roles(request.user)
        if instance.initiated_by_id == request.user.id and 'ADMIN' not in roles:
            return error_response(
                'Separation of duties violation: Initiator cannot approve their own submission.',
                status.HTTP_403_FORBIDDEN,
            )

        if not _check_approval_auth(instance, request.user):
            role_needed = instance.current_step.approver_role if instance.current_step else 'ADMIN'
            return error_response(f'Forbidden: This step requires role {role_needed}', status.HTTP_403_FORBIDDEN)

        with transaction.atomic():
            ApprovalAction.objects.create(
                instance=instance,
                step=instance.current_step,
                action='APPROVE',
                actor=request.user,
                comments=comments,
            )

            doc_amount = 0.0
            if instance.document_type == 'PURCHASE_REQUISITION':
                pr = PurchaseRequisition.objects.filter(id=instance.document_id).first()
                doc_amount = pr.total_estimated_cost if pr else 0.0

            current_order = instance.current_step.step_order if instance.current_step else 1
            candidate_steps = [
                s for s in instance.workflow.steps.order_by('step_order') if s.step_order > current_order
            ]
            next_step = None
            for s in candidate_steps:
                if s.min_amount is not None and doc_amount < s.min_amount:
                    continue
                if s.max_amount is not None and doc_amount > s.max_amount:
                    continue
                next_step = s
                break

            is_finance_final = 'FINANCE_APPROVER' in roles and instance.document_type == 'PURCHASE_REQUISITION'

            if next_step and not (instance.current_step and instance.current_step.is_final) and not is_finance_final:
                instance.current_step = next_step
                instance.status = 'PENDING'
                instance.save(update_fields=['current_step', 'status', 'updated_at'])

                notify_users_by_role(
                    next_step.approver_role,
                    f'Pending Approval: Step {next_step.step_order} ({instance.document_type})',
                    f'Document advanced to {next_step.step_name} for review.',
                    '/approvals',
                    'APPROVAL',
                )
            else:
                instance.status = 'APPROVED'
                instance.save(update_fields=['status', 'updated_at'])

                if instance.document_type == 'PURCHASE_REQUISITION':
                    PurchaseRequisition.objects.filter(id=instance.document_id).update(status='APPROVED')

                create_notification(
                    instance.initiated_by_id,
                    f'Approved: {instance.document_type}',
                    f'Your {instance.document_type} has received final approval.',
                    'SUCCESS',
                )

        log_audit(
            actor_id=str(request.user.id),
            action='APPROVE',
            entity='ApprovalInstance',
            entity_id=str(instance.id),
            reference=f'{instance.document_type} / {instance.document_id}',
            after_value={'comments': comments, 'status': instance.status},
        )
        return success_response(
            message='Approval step completed',
            data={'id': str(instance.id), 'status': instance.status},
        )


class ApprovalRejectView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        comments = request.data.get('comments') or ''
        instance = ApprovalInstance.objects.select_related('current_step').filter(id=pk).first()
        if not instance or instance.status != 'PENDING':
            return error_response('Invalid or non-pending approval instance', status.HTTP_400_BAD_REQUEST)

        if not _check_approval_auth(instance, request.user):
            role_needed = instance.current_step.approver_role if instance.current_step else 'ADMIN'
            return error_response(f'Forbidden: This step requires role {role_needed}', status.HTTP_403_FORBIDDEN)

        with transaction.atomic():
            ApprovalAction.objects.create(
                instance=instance,
                step=instance.current_step,
                action='REJECT',
                actor=request.user,
                comments=comments,
            )
            instance.status = 'REJECTED'
            instance.save(update_fields=['status', 'updated_at'])
            if instance.document_type == 'PURCHASE_REQUISITION':
                PurchaseRequisition.objects.filter(id=instance.document_id).update(status='REJECTED')

        create_notification(
            instance.initiated_by_id,
            f'Rejected: {instance.document_type}',
            f"Your {instance.document_type} was rejected. Reason: {comments or 'No comment provided'}",
            'ALERT',
        )
        log_audit(
            actor_id=str(request.user.id),
            action='REJECT',
            entity='ApprovalInstance',
            entity_id=str(instance.id),
            reference=f'{instance.document_type} / {instance.document_id}',
        )
        return success_response(message='Document rejected')


class ApprovalReturnView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        comments = request.data.get('comments') or ''
        instance = ApprovalInstance.objects.select_related('current_step').filter(id=pk).first()
        if not instance or instance.status != 'PENDING':
            return error_response('Invalid or non-pending approval instance', status.HTTP_400_BAD_REQUEST)

        if not _check_approval_auth(instance, request.user):
            role_needed = instance.current_step.approver_role if instance.current_step else 'ADMIN'
            return error_response(f'Forbidden: This step requires role {role_needed}', status.HTTP_403_FORBIDDEN)

        with transaction.atomic():
            ApprovalAction.objects.create(
                instance=instance,
                step=instance.current_step,
                action='RETURN',
                actor=request.user,
                comments=comments,
            )
            instance.status = 'RETURNED'
            instance.save(update_fields=['status', 'updated_at'])
            if instance.document_type == 'PURCHASE_REQUISITION':
                PurchaseRequisition.objects.filter(id=instance.document_id).update(status='DRAFT')

        create_notification(
            instance.initiated_by_id,
            f'Returned for Correction: {instance.document_type}',
            f"Your {instance.document_type} was returned for edits. Feedback: {comments or 'Please revise'}",
            'WARNING',
        )
        log_audit(
            actor_id=str(request.user.id),
            action='RETURN',
            entity='ApprovalInstance',
            entity_id=str(instance.id),
            reference=f'{instance.document_type} / {instance.document_id}',
            after_value={'comments': comments, 'status': 'RETURNED'},
        )
        return success_response(message='Returned for correction')
