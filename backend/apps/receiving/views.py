import time
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from config.responses import error_response, success_response
from apps.accounts.permissions import require_roles
from apps.inventory.models import StockBalance, StockMovement
from apps.procurement.models import PurchaseOrder, PurchaseOrderItem, PurchaseRequisition
from apps.receiving.models import GoodsReceipt, GoodsReceiptItem, PutawayTask
from apps.reports.tasks import create_notification, log_audit
from apps.warehouse.models import WarehouseBin


def _serialize_grn(grn):
    return {
        'id': str(grn.id),
        'grnNumber': grn.grn_number,
        'purchaseOrderId': str(grn.purchase_order_id) if grn.purchase_order_id else None,
        'purchaseOrder': {'id': str(grn.purchase_order.id), 'poNumber': grn.purchase_order.po_number} if grn.purchase_order else None,
        'supplier': {'id': str(grn.supplier.id), 'name': grn.supplier.name},
        'warehouse': {'id': str(grn.warehouse.id), 'name': grn.warehouse.name, 'code': grn.warehouse.code},
        'receivedBy': {'id': str(grn.received_by.id), 'username': grn.received_by.username},
        'status': grn.status,
        'remarks': grn.remarks,
        'createdAt': grn.created_at.isoformat(),
        'items': [
            {
                'id': str(gi.id),
                'productId': str(gi.product_id),
                'product': {
                    'id': str(gi.product.id),
                    'sku': gi.product.sku,
                    'name': gi.product.name,
                    'uom': {'symbol': gi.product.uom.symbol},
                },
                'deliveredQty': gi.delivered_qty,
                'acceptedQty': gi.accepted_qty,
                'damagedQty': gi.damaged_qty,
                'rejectedQty': gi.rejected_qty,
                'batchNumber': gi.batch_number,
                'putawayTasks': [
                    {
                        'id': str(pt.id),
                        'status': pt.status,
                        'quantity': pt.quantity,
                        'targetBin': {
                            'id': str(pt.target_bin.id),
                            'code': pt.target_bin.code,
                            'name': pt.target_bin.name,
                        },
                        'assignedTo': {'username': pt.assigned_to.username} if pt.assigned_to else None,
                    }
                    for pt in gi.putaway_tasks.select_related('target_bin', 'assigned_to').all()
                ],
            }
            for gi in grn.items.select_related('product__uom').all()
        ],
    }


def _serialize_putaway_task(pt):
    return {
        'id': str(pt.id),
        'quantity': pt.quantity,
        'status': pt.status,
        'completedAt': pt.completed_at.isoformat() if pt.completed_at else None,
        'createdAt': pt.created_at.isoformat(),
        'product': {
            'id': str(pt.product.id),
            'sku': pt.product.sku,
            'name': pt.product.name,
            'uom': {'symbol': pt.product.uom.symbol},
        },
        'targetBin': {
            'id': str(pt.target_bin.id),
            'code': pt.target_bin.code,
            'name': pt.target_bin.name,
            'binType': pt.target_bin.bin_type,
            'warehouseId': str(pt.target_bin.warehouse_id),
            'warehouse': {
                'id': str(pt.target_bin.warehouse.id),
                'code': pt.target_bin.warehouse.code,
                'name': pt.target_bin.warehouse.name,
            },
            'rack': {'code': pt.target_bin.rack.code, 'name': pt.target_bin.rack.name} if pt.target_bin.rack else None,
        },
        'assignedTo': {'id': str(pt.assigned_to.id), 'username': pt.assigned_to.username} if pt.assigned_to else None,
        'goodsReceiptItem': {
            'id': str(pt.goods_receipt_item.id),
            'batchNumber': pt.goods_receipt_item.batch_number,
            'goodsReceipt': {
                'id': str(pt.goods_receipt_item.goods_receipt.id),
                'grnNumber': pt.goods_receipt_item.goods_receipt.grn_number,
                'warehouseId': str(pt.goods_receipt_item.goods_receipt.warehouse_id),
            },
        },
    }


class GoodsReceiptListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), require_roles('ADMIN', 'WAREHOUSE_MANAGER', 'WAREHOUSE_STAFF')()]
        return [IsAuthenticated()]

    def get(self, request):
        receipts = (
            GoodsReceipt.objects.select_related('purchase_order', 'supplier', 'warehouse', 'received_by')
            .prefetch_related('items__product__uom', 'items__putaway_tasks__target_bin', 'items__putaway_tasks__assigned_to')
            .order_by('-created_at')
        )
        return success_response(data=[_serialize_grn(r) for r in receipts])

    def post(self, request):
        po_id = request.data.get('purchaseOrderId') or None
        supplier_id = request.data.get('supplierId')
        warehouse_id = request.data.get('warehouseId')
        items = request.data.get('items') or []
        if not supplier_id or not warehouse_id or not items:
            return error_response('supplierId, warehouseId, and items are required')

        grn_number = f"GRN-{str(int(time.time() * 1000))[-6:]}"

        with transaction.atomic():
            grn = GoodsReceipt.objects.create(
                grn_number=grn_number,
                purchase_order_id=po_id,
                supplier_id=supplier_id,
                warehouse_id=warehouse_id,
                received_by=request.user,
                status='PUTAWAY_PENDING',
                remarks=request.data.get('remarks'),
            )

            for item in items:
                resolved_po_item_id = item.get('poItemId')
                if not resolved_po_item_id and po_id:
                    po_item = PurchaseOrderItem.objects.filter(
                        purchase_order_id=po_id, product_id=item['productId']
                    ).first()
                    if po_item:
                        resolved_po_item_id = po_item.id

                accepted_qty = float(item['acceptedQty'])
                grn_item = GoodsReceiptItem.objects.create(
                    goods_receipt=grn,
                    po_item_id=resolved_po_item_id,
                    product_id=item['productId'],
                    delivered_qty=float(item['deliveredQty']),
                    accepted_qty=accepted_qty,
                    damaged_qty=float(item.get('damagedQty', 0)),
                    rejected_qty=float(item.get('rejectedQty', 0)),
                    batch_number=item.get('batchNumber') or None,
                    remarks=item.get('remarks') or None,
                )

                if resolved_po_item_id:
                    PurchaseOrderItem.objects.filter(id=resolved_po_item_id).update(
                        received_qty=F('received_qty') + accepted_qty
                    )

                if accepted_qty > 0:
                    target_bin_id = item.get('targetBinId')
                    if not target_bin_id:
                        default_bin = WarehouseBin.objects.filter(warehouse_id=warehouse_id, is_active=True).first()
                        if default_bin:
                            target_bin_id = default_bin.id
                    if not target_bin_id:
                        any_bin = WarehouseBin.objects.filter(is_active=True).first()
                        if any_bin:
                            target_bin_id = any_bin.id
                    if target_bin_id:
                        PutawayTask.objects.create(
                            goods_receipt_item=grn_item,
                            product_id=item['productId'],
                            quantity=accepted_qty,
                            target_bin_id=target_bin_id,
                            status='PENDING',
                            assigned_to=request.user,
                        )

            linked_req = None
            if po_id:
                po_items = list(PurchaseOrderItem.objects.filter(purchase_order_id=po_id))
                all_received = all(poi.received_qty >= poi.ordered_qty for poi in po_items)
                any_received = any(poi.received_qty > 0 for poi in po_items)
                po_status = 'RECEIVED' if all_received else ('PARTIALLY_RECEIVED' if any_received else 'APPROVED')

                PurchaseOrder.objects.filter(id=po_id).update(status=po_status)
                updated_po = PurchaseOrder.objects.filter(id=po_id).first()

                if updated_po and updated_po.requisition_id:
                    linked_pos = list(PurchaseOrder.objects.filter(requisition_id=updated_po.requisition_id))
                    all_pos_recv = len(linked_pos) > 0 and all(po.status == 'RECEIVED' for po in linked_pos)
                    any_pos_recv = any(po.status in ('RECEIVED', 'PARTIALLY_RECEIVED') for po in linked_pos)
                    pr_status = 'FULFILLED' if all_pos_recv else ('PARTIALLY_FULFILLED' if any_pos_recv else 'ORDERED')
                    PurchaseRequisition.objects.filter(id=updated_po.requisition_id).update(status=pr_status)
                    linked_req = PurchaseRequisition.objects.filter(id=updated_po.requisition_id).first()

        serialized = _serialize_grn(grn)
        log_audit(
            actor_id=str(request.user.id),
            action='CREATE',
            entity='GoodsReceipt',
            entity_id=str(grn.id),
            reference=grn.grn_number,
            after_value=serialized,
        )
        if linked_req:
            log_audit(
                actor_id=str(request.user.id),
                action='FULFILL' if linked_req.status == 'FULFILLED' else 'PARTIAL_RECEIPT',
                entity='PurchaseRequisition',
                entity_id=str(linked_req.id),
                reference=linked_req.pr_number,
                after_value={'status': linked_req.status},
            )
            create_notification(
                linked_req.requested_by_id,
                f"Requisition {'Fulfilled' if linked_req.status == 'FULFILLED' else 'Updated'}: {linked_req.pr_number}",
                f'Shipment received at warehouse for requisition {linked_req.pr_number} (GRN {grn.grn_number}).',
                'SUCCESS',
                '/procurement',
            )

        return success_response(data=serialized, status_code=status.HTTP_201_CREATED)


class PutawayTaskListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        tasks = PutawayTask.objects.select_related(
            'product__uom', 'target_bin__warehouse', 'target_bin__rack', 'assigned_to', 'goods_receipt_item__goods_receipt'
        ).order_by('-created_at')
        return success_response(data=[_serialize_putaway_task(t) for t in tasks])


class ConfirmPutawayView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN', 'WAREHOUSE_MANAGER', 'WAREHOUSE_STAFF')]

    def post(self, request, pk):
        task = (
            PutawayTask.objects.select_related('product__uom', 'goods_receipt_item__goods_receipt', 'target_bin')
            .filter(id=pk)
            .first()
        )
        if not task:
            return error_response('Putaway task not found', status.HTTP_404_NOT_FOUND)
        if task.status == 'COMPLETED':
            return error_response('Putaway task is already completed', status.HTTP_400_BAD_REQUEST)

        target_bin_id = request.data.get('targetBinId') or str(task.target_bin_id)
        quantity = float(request.data.get('quantity') or task.quantity)

        bin_obj = WarehouseBin.objects.filter(id=target_bin_id, is_active=True).first()
        if not bin_obj:
            return error_response('Selected target bin is invalid or inactive', status.HTTP_400_BAD_REQUEST)

        batch_val = task.goods_receipt_item.batch_number or ''
        grn_number = task.goods_receipt_item.goods_receipt.grn_number

        with transaction.atomic():
            task_locked = PutawayTask.objects.select_for_update().get(id=pk)
            if task_locked.status == 'COMPLETED':
                return error_response('Putaway task is already completed', status.HTTP_400_BAD_REQUEST)

            task_locked.status = 'COMPLETED'
            task_locked.target_bin = bin_obj
            task_locked.completed_at = timezone.now()
            task_locked.save(update_fields=['status', 'target_bin', 'completed_at', 'updated_at'])

            txn_number = f"TXN-GRN-{str(int(time.time() * 1000))[-6:]}"
            movement = StockMovement.objects.create(
                transaction_number=txn_number,
                product=task.product,
                dest_warehouse_id=bin_obj.warehouse_id,
                dest_bin=bin_obj,
                quantity=quantity,
                uom=task.product.uom,
                transaction_type='RECEIPT',
                reference_type='GOODS_RECEIPT',
                reference_id=grn_number,
                batch_number=batch_val or None,
                performed_by=request.user,
                notes=f'Putaway confirmed for GRN {grn_number}',
            )

            bal = (
                StockBalance.objects.select_for_update()
                .filter(product=task.product, warehouse_id=bin_obj.warehouse_id, bin=bin_obj, batch_number=batch_val)
                .first()
            )
            if bal:
                bal.on_hand_qty += quantity
                bal.last_movement_at = timezone.now()
                bal.save(update_fields=['on_hand_qty', 'last_movement_at', 'updated_at'])
            else:
                bal = StockBalance.objects.create(
                    product=task.product,
                    warehouse_id=bin_obj.warehouse_id,
                    bin=bin_obj,
                    batch_number=batch_val,
                    on_hand_qty=quantity,
                )

            grn_id = task.goods_receipt_item.goods_receipt_id
            remaining = PutawayTask.objects.filter(goods_receipt_item__goods_receipt_id=grn_id).exclude(status='COMPLETED').count()
            fully_putaway_po = None
            if remaining == 0:
                GoodsReceipt.objects.filter(id=grn_id).update(status='COMPLETED')
                po_id = task.goods_receipt_item.goods_receipt.purchase_order_id
                if po_id:
                    incomplete_grns = GoodsReceipt.objects.filter(purchase_order_id=po_id).exclude(status='COMPLETED').count()
                    if incomplete_grns == 0:
                        fully_putaway_po = PurchaseOrder.objects.select_related('requisition').filter(id=po_id).first()

        log_audit(
            actor_id=str(request.user.id),
            action='POST_LEDGER',
            entity='StockMovement',
            entity_id=str(movement.id),
            reference=movement.transaction_number,
            after_value={
                'product': task.product.sku,
                'quantity': quantity,
                'destBin': bin_obj.code,
                'warehouseId': str(bin_obj.warehouse_id),
            },
        )
        if fully_putaway_po and fully_putaway_po.requisition:
            create_notification(
                fully_putaway_po.requisition.requested_by_id,
                f'Stock Stored in Warehouse: {fully_putaway_po.requisition.pr_number}',
                f'Putaway completed for order {fully_putaway_po.po_number}. Items are placed in warehouse bins.',
                'SUCCESS',
                '/procurement',
            )

        return success_response(
            message='Putaway completed and stock ledger posted successfully',
            data={'task': _serialize_putaway_task(task_locked), 'balanceId': str(bal.id), 'transactionNumber': movement.transaction_number},
        )
