import time
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from config.responses import error_response, success_response
from apps.accounts.models import Department
from apps.accounts.permissions import get_user_roles, require_roles
from apps.approvals.models import ApprovalInstance, ApprovalWorkflow
from apps.procurement.models import (
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseRequisition,
    PurchaseRequisitionItem,
    Supplier,
)
from apps.reports.tasks import log_audit, notify_users_by_role


def _serialize_pr(pr, instance=None):
    return {
        'id': str(pr.id),
        'prNumber': pr.pr_number,
        'departmentId': str(pr.department_id),
        'department': {'id': str(pr.department.id), 'code': pr.department.code, 'name': pr.department.name},
        'requestedById': str(pr.requested_by_id),
        'requestedBy': {'id': str(pr.requested_by.id), 'username': pr.requested_by.username, 'email': pr.requested_by.email},
        'justification': pr.justification,
        'status': pr.status,
        'totalEstimatedCost': pr.total_estimated_cost,
        'createdAt': pr.created_at.isoformat(),
        'updatedAt': pr.updated_at.isoformat(),
        'items': [
            {
                'id': str(item.id),
                'productId': str(item.product_id),
                'product': {'id': str(item.product.id), 'sku': item.product.sku, 'name': item.product.name},
                'quantity': item.quantity,
                'estimatedUnitCost': item.estimated_unit_cost,
                'estimatedTotalCost': item.estimated_total_cost,
                'notes': item.notes,
            }
            for item in pr.items.select_related('product').all()
        ],
        'purchaseOrders': [
            {
                'id': str(po.id),
                'poNumber': po.po_number,
                'status': po.status,
                'totalAmount': po.total_amount,
                'createdAt': po.created_at.isoformat(),
                'orderDate': po.order_date.isoformat(),
                'supplier': {'id': str(po.supplier.id), 'name': po.supplier.name, 'code': po.supplier.code},
                'items': [
                    {
                        'id': str(poi.id),
                        'productId': str(poi.product_id),
                        'orderedQty': poi.ordered_qty,
                        'receivedQty': poi.received_qty,
                    }
                    for poi in po.items.all()
                ],
                'goodsReceipts': [
                    {
                        'id': str(grn.id),
                        'grnNumber': grn.grn_number,
                        'status': grn.status,
                        'createdAt': grn.created_at.isoformat(),
                        'warehouse': {'id': str(grn.warehouse.id), 'name': grn.warehouse.name, 'code': grn.warehouse.code},
                    }
                    for grn in po.goods_receipts.select_related('warehouse').all()
                ],
            }
            for po in pr.purchase_orders.select_related('supplier').prefetch_related('items', 'goods_receipts__warehouse').all()
        ],
        'approvalInstance': {
            'id': str(instance.id),
            'status': instance.status,
            'currentStep': {
                'id': str(instance.current_step.id),
                'stepOrder': instance.current_step.step_order,
                'stepName': instance.current_step.step_name,
                'approverRole': instance.current_step.approver_role,
            } if instance.current_step else None,
            'actions': [
                {
                    'id': str(act.id),
                    'action': act.action,
                    'comments': act.comments,
                    'actionDate': act.action_date.isoformat(),
                    'actor': {'id': str(act.actor.id), 'username': act.actor.username},
                    'step': {'stepName': act.step.step_name} if act.step else None,
                }
                for act in instance.actions.select_related('actor', 'step').all()
            ],
        } if instance else None,
    }


def _serialize_po(po):
    return {
        'id': str(po.id),
        'poNumber': po.po_number,
        'requisitionId': str(po.requisition_id) if po.requisition_id else None,
        'supplierId': str(po.supplier_id),
        'supplier': {'id': str(po.supplier.id), 'code': po.supplier.code, 'name': po.supplier.name},
        'status': po.status,
        'orderDate': po.order_date.isoformat(),
        'expectedDeliveryDate': po.expected_delivery_date.isoformat() if po.expected_delivery_date else None,
        'totalAmount': po.total_amount,
        'notes': po.notes,
        'createdBy': {'id': str(po.created_by.id), 'username': po.created_by.username},
        'approvedBy': {'id': str(po.approved_by.id), 'username': po.approved_by.username} if po.approved_by else None,
        'requisition': {
            'id': str(po.requisition.id),
            'prNumber': po.requisition.pr_number,
            'status': po.requisition.status,
            'totalEstimatedCost': po.requisition.total_estimated_cost,
            'requestedBy': {'username': po.requisition.requested_by.username},
        } if po.requisition else None,
        'items': [
            {
                'id': str(i.id),
                'productId': str(i.product_id),
                'product': {'id': str(i.product.id), 'sku': i.product.sku, 'name': i.product.name},
                'orderedQty': i.ordered_qty,
                'receivedQty': i.received_qty,
                'cancelledQty': i.cancelled_qty,
                'unitPrice': i.unit_price,
                'totalPrice': i.total_price,
            }
            for i in po.items.select_related('product').all()
        ],
        'goodsReceipts': [
            {
                'id': str(g.id),
                'grnNumber': g.grn_number,
                'status': g.status,
                'createdAt': g.created_at.isoformat(),
                'warehouse': {'id': str(g.warehouse.id), 'name': g.warehouse.name, 'code': g.warehouse.code},
                'receivedBy': {'username': g.received_by.username},
                'items': [
                    {
                        'id': str(gi.id),
                        'deliveredQty': gi.delivered_qty,
                        'acceptedQty': gi.accepted_qty,
                        'product': {'id': str(gi.product.id), 'name': gi.product.name, 'sku': gi.product.sku},
                        'putawayTasks': [
                            {
                                'id': str(pt.id),
                                'status': pt.status,
                                'quantity': pt.quantity,
                                'targetBin': {
                                    'id': str(pt.target_bin.id),
                                    'code': pt.target_bin.code,
                                    'name': pt.target_bin.name,
                                    'binType': pt.target_bin.bin_type,
                                },
                            }
                            for pt in gi.putaway_tasks.select_related('target_bin').all()
                        ],
                    }
                    for gi in g.items.select_related('product').prefetch_related('putaway_tasks__target_bin').all()
                ],
            }
            for g in po.goods_receipts.select_related('warehouse', 'received_by').all()
        ],
    }


class SupplierListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        suppliers = Supplier.objects.filter(is_active=True).prefetch_related('contacts').order_by('name')
        data = [
            {
                'id': str(s.id),
                'code': s.code,
                'name': s.name,
                'contactPerson': s.contact_person,
                'email': s.email,
                'phone': s.phone,
                'address': s.address,
                'paymentTerms': s.payment_terms,
                'rating': s.rating,
                'isActive': s.is_active,
            }
            for s in suppliers
        ]
        return success_response(data=data)


class DepartmentListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        depts = Department.objects.all().order_by('name')
        return success_response(data=[{'id': str(d.id), 'code': d.code, 'name': d.name} for d in depts])


class RequisitionListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), require_roles('ADMIN', 'DEPARTMENT_MANAGER', 'PROCUREMENT_OFFICER')()]
        return [IsAuthenticated()]

    def get(self, request):
        prs = (
            PurchaseRequisition.objects.select_related('department', 'requested_by')
            .prefetch_related('items__product', 'purchase_orders__supplier', 'purchase_orders__items')
            .order_by('-created_at')
        )
        pr_ids = [pr.id for pr in prs]
        instances = (
            ApprovalInstance.objects.filter(document_type='PURCHASE_REQUISITION', document_id__in=pr_ids)
            .select_related('current_step')
            .prefetch_related('actions__actor', 'actions__step')
            .order_by('-created_at')
        )
        inst_map = {}
        for inst in instances:
            if inst.document_id not in inst_map:
                inst_map[inst.document_id] = inst

        return success_response(data=[_serialize_pr(pr, inst_map.get(pr.id)) for pr in prs])

    @transaction.atomic
    def post(self, request):
        items = request.data.get('items') or []
        justification = request.data.get('justification') or ''
        dept_id = request.data.get('departmentId')
        if not dept_id or len(justification.strip()) < 5 or not items:
            return error_response('departmentId, justification (min 5 chars), and at least one item are required')

        pr_number = f"PR-{str(int(time.time() * 1000))[-6:]}"
        total_cost = sum(float(i['quantity']) * float(i['estimatedUnitCost']) for i in items)

        pr = PurchaseRequisition.objects.create(
            pr_number=pr_number,
            department_id=dept_id,
            requested_by=request.user,
            justification=justification,
            status='DRAFT',
            total_estimated_cost=total_cost,
        )
        for i in items:
            qty = float(i['quantity'])
            unit_cost = float(i['estimatedUnitCost'])
            PurchaseRequisitionItem.objects.create(
                requisition=pr,
                product_id=i['productId'],
                quantity=qty,
                estimated_unit_cost=unit_cost,
                estimated_total_cost=qty * unit_cost,
                notes=i.get('notes'),
            )

        serialized = _serialize_pr(pr)
        log_audit(
            actor_id=str(request.user.id),
            action='CREATE',
            entity='PurchaseRequisition',
            entity_id=str(pr.id),
            reference=pr.pr_number,
            after_value=serialized,
        )
        return success_response(data=serialized, status_code=status.HTTP_201_CREATED)


class SubmitRequisitionView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN', 'DEPARTMENT_MANAGER', 'PROCUREMENT_OFFICER')]

    @transaction.atomic
    def post(self, request, pk):
        pr = PurchaseRequisition.objects.select_for_update().filter(id=pk).first()
        if not pr:
            return error_response('Requisition not found', status.HTTP_404_NOT_FOUND)
        if pr.status != 'DRAFT':
            return error_response(f'Cannot submit requisition in status {pr.status}')

        workflow = ApprovalWorkflow.objects.prefetch_related('steps').filter(document_type='PURCHASE_REQUISITION').first()
        roles = get_user_roles(request.user)

        if workflow and workflow.steps.exists():
            steps = list(workflow.steps.order_by('step_order'))
            is_dept_mgr = 'DEPARTMENT_MANAGER' in roles
            finance_step = next((s for s in steps if s.approver_role == 'FINANCE_APPROVER'), None)
            assigned_step = finance_step if (is_dept_mgr and finance_step) else steps[0]

            ApprovalInstance.objects.create(
                workflow=workflow,
                document_type='PURCHASE_REQUISITION',
                document_id=pr.id,
                current_step=assigned_step,
                status='PENDING',
                initiated_by=request.user,
            )
            pr.status = 'SUBMITTED'
            pr.save(update_fields=['status', 'updated_at'])

            notify_users_by_role(
                assigned_step.approver_role,
                f'Pending Approval: {pr.pr_number}',
                f'Purchase requisition {pr.pr_number} is submitted for your review (${pr.total_estimated_cost:.2f}).',
                '/approvals',
                'APPROVAL',
            )
        else:
            pr.status = 'APPROVED'
            pr.save(update_fields=['status', 'updated_at'])

        log_audit(
            actor_id=str(request.user.id),
            action='SUBMIT',
            entity='PurchaseRequisition',
            entity_id=str(pr.id),
            reference=pr.pr_number,
        )
        return success_response(data=_serialize_pr(pr))


class OrderListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), require_roles('ADMIN', 'PROCUREMENT_OFFICER')()]
        return [IsAuthenticated()]

    def get(self, request):
        orders = (
            PurchaseOrder.objects.select_related('supplier', 'created_by', 'approved_by', 'requisition__requested_by')
            .prefetch_related('items__product', 'goods_receipts__warehouse', 'goods_receipts__received_by')
            .order_by('-created_at')
        )
        return success_response(data=[_serialize_po(o) for o in orders])

    @transaction.atomic
    def post(self, request):
        items = request.data.get('items') or []
        supplier_id = request.data.get('supplierId')
        req_id = request.data.get('requisitionId') or None
        if not supplier_id or not items:
            return error_response('supplierId and at least one item are required')

        po_number = f"PO-{str(int(time.time() * 1000))[-6:]}"
        total_amount = sum(float(i['orderedQty']) * float(i['unitPrice']) for i in items)

        expected_dt = request.data.get('expectedDeliveryDate')
        po = PurchaseOrder.objects.create(
            po_number=po_number,
            requisition_id=req_id,
            supplier_id=supplier_id,
            status='APPROVED',
            order_date=timezone.now(),
            expected_delivery_date=expected_dt if expected_dt else None,
            total_amount=total_amount,
            notes=request.data.get('notes'),
            created_by=request.user,
            approved_by=request.user,
        )
        for i in items:
            qty = float(i['orderedQty'])
            price = float(i['unitPrice'])
            PurchaseOrderItem.objects.create(
                purchase_order=po,
                product_id=i['productId'],
                ordered_qty=qty,
                unit_price=price,
                total_price=qty * price,
            )

        if req_id:
            PurchaseRequisition.objects.filter(id=req_id).update(status='ORDERED')

        serialized = _serialize_po(po)
        log_audit(
            actor_id=str(request.user.id),
            action='CREATE',
            entity='PurchaseOrder',
            entity_id=str(po.id),
            reference=po.po_number,
            after_value=serialized,
        )
        return success_response(data=serialized, status_code=status.HTTP_201_CREATED)
