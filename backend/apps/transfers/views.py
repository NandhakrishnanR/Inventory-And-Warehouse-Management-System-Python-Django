import random
import time
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from config.responses import error_response, success_response
from apps.accounts.permissions import require_roles
from apps.inventory.models import StockBalance, StockMovement
from apps.reports.tasks import log_audit
from apps.transfers.models import StockTransfer, StockTransferItem, TransferDispatch, TransferReceipt


def _serialize_transfer(trf):
    return {
        'id': str(trf.id),
        'transferNumber': trf.transfer_number,
        'sourceWarehouseId': str(trf.source_warehouse_id),
        'destWarehouseId': str(trf.dest_warehouse_id),
        'sourceWarehouse': {'id': str(trf.source_warehouse.id), 'code': trf.source_warehouse.code, 'name': trf.source_warehouse.name},
        'destWarehouse': {'id': str(trf.dest_warehouse.id), 'code': trf.dest_warehouse.code, 'name': trf.dest_warehouse.name},
        'status': trf.status,
        'reason': trf.reason,
        'notes': trf.notes,
        'createdAt': trf.created_at.isoformat(),
        'requestedBy': {'id': str(trf.requested_by.id), 'username': trf.requested_by.username},
        'approvedBy': {'id': str(trf.approved_by.id), 'username': trf.approved_by.username} if trf.approved_by else None,
        'dispatches': [
            {
                'id': str(d.id),
                'dispatchDate': d.dispatch_date.isoformat(),
                'trackingNumber': d.tracking_number,
                'carrier': d.carrier,
                'notes': d.notes,
                'dispatchedBy': {'id': str(d.dispatched_by.id), 'username': d.dispatched_by.username},
            }
            for d in trf.dispatches.select_related('dispatched_by').all()
        ],
        'receipts': [
            {
                'id': str(r.id),
                'receiptDate': r.receipt_date.isoformat(),
                'notes': r.notes,
                'hasDiscrepancy': r.has_discrepancy,
                'receivedBy': {'id': str(r.received_by.id), 'username': r.received_by.username},
            }
            for r in trf.receipts.select_related('received_by').all()
        ],
        'items': [
            {
                'id': str(i.id),
                'productId': str(i.product_id),
                'requestedQty': i.requested_qty,
                'dispatchedQty': i.dispatched_qty,
                'receivedQty': i.received_qty,
                'discrepancyQty': i.discrepancy_qty,
                'status': i.status,
                'batchNumber': i.batch_number,
                'product': {'id': str(i.product.id), 'sku': i.product.sku, 'name': i.product.name, 'uom': {'symbol': i.product.uom.symbol}},
                'sourceBin': {'id': str(i.source_bin.id), 'code': i.source_bin.code, 'name': i.source_bin.name} if i.source_bin else None,
                'destBin': {'id': str(i.dest_bin.id), 'code': i.dest_bin.code, 'name': i.dest_bin.name} if i.dest_bin else None,
            }
            for i in trf.items.select_related('product__uom', 'source_bin', 'dest_bin').all()
        ],
    }


class TransferListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), require_roles('ADMIN', 'INVENTORY_MANAGER', 'WAREHOUSE_MANAGER')()]
        return [IsAuthenticated()]

    def get(self, request):
        qs = StockTransfer.objects.select_related(
            'source_warehouse', 'dest_warehouse', 'requested_by', 'approved_by'
        ).prefetch_related('dispatches__dispatched_by', 'receipts__received_by', 'items__product__uom', 'items__source_bin', 'items__dest_bin')

        status_filter = request.query_params.get('status')
        wh_id = request.query_params.get('warehouseId')
        if status_filter:
            qs = qs.filter(status=status_filter)
        if wh_id:
            qs = qs.filter(Q(source_warehouse_id=wh_id) | Q(dest_warehouse_id=wh_id))

        return success_response(data=[_serialize_transfer(t) for t in qs.order_by('-created_at')])

    @transaction.atomic
    def post(self, request):
        src_wh = request.data.get('sourceWarehouseId')
        dst_wh = request.data.get('destWarehouseId')
        reason = request.data.get('reason') or ''
        items = request.data.get('items') or []

        if not src_wh or not dst_wh or len(reason.strip()) < 3 or not items:
            return error_response('sourceWarehouseId, destWarehouseId, reason (min 3 chars), and items are required')
        if src_wh == dst_wh:
            return error_response('Source warehouse and destination warehouse cannot be the same facility.')

        prepared_items = []
        for item in items:
            req_qty = float(item['requestedQty'])
            src_bin_id = item.get('sourceBinId')
            batch = item.get('batchNumber')

            bal_qs = StockBalance.objects.filter(product_id=item['productId'], warehouse_id=src_wh)
            if src_bin_id:
                bal_qs = bal_qs.filter(bin_id=src_bin_id)
            if batch:
                bal_qs = bal_qs.filter(batch_number=batch)
            balance = bal_qs.order_by('-on_hand_qty').first()
            if not balance and not src_bin_id:
                balance = StockBalance.objects.filter(product_id=item['productId'], warehouse_id=src_wh, on_hand_qty__gt=0).order_by('-on_hand_qty').first()

            available = (balance.on_hand_qty - balance.reserved_qty) if balance else 0.0
            if not balance or available < req_qty:
                return error_response(
                    f'Insufficient available stock in source location for item. Available: {available}, Requested: {req_qty}'
                )
            prepared_items.append({
                'product_id': item['productId'],
                'source_bin_id': src_bin_id or balance.bin_id,
                'dest_bin_id': item.get('destBinId') or None,
                'requested_qty': req_qty,
                'batch_number': batch or balance.batch_number or None,
            })

        transfer = StockTransfer.objects.create(
            transfer_number=f"TRF-{str(int(time.time() * 1000))[-6:]}",
            source_warehouse_id=src_wh,
            dest_warehouse_id=dst_wh,
            status='APPROVED',
            requested_by=request.user,
            approved_by=request.user,
            reason=reason,
            notes=request.data.get('notes'),
        )
        for pi in prepared_items:
            StockTransferItem.objects.create(stock_transfer=transfer, **pi)

        serialized = _serialize_transfer(transfer)
        log_audit(
            actor_id=str(request.user.id),
            action='CREATE',
            entity='StockTransfer',
            entity_id=str(transfer.id),
            reference=transfer.transfer_number,
            after_value=serialized,
        )
        return success_response(data=serialized, status_code=status.HTTP_201_CREATED)


class DispatchTransferView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN', 'WAREHOUSE_MANAGER', 'WAREHOUSE_STAFF')]

    def post(self, request, pk):
        transfer = StockTransfer.objects.prefetch_related('items__product__uom').filter(id=pk).first()
        if not transfer:
            return error_response('Transfer not found', status.HTTP_404_NOT_FOUND)
        if transfer.status != 'APPROVED':
            return error_response(f'Cannot dispatch transfer in status {transfer.status}')

        with transaction.atomic():
            TransferDispatch.objects.create(
                stock_transfer=transfer,
                dispatched_by=request.user,
                tracking_number=request.data.get('trackingNumber'),
                carrier=request.data.get('carrier'),
                notes=request.data.get('notes'),
            )

            for item in transfer.items.all():
                source_bin_id = item.source_bin_id
                batch_no = item.batch_number

                qs = StockBalance.objects.select_for_update().filter(
                    product_id=item.product_id, warehouse_id=transfer.source_warehouse_id
                )
                source_bal = None
                if source_bin_id and batch_no:
                    source_bal = qs.filter(bin_id=source_bin_id, batch_number=batch_no, on_hand_qty__gte=item.requested_qty).first()
                if not source_bal and source_bin_id:
                    source_bal = qs.filter(bin_id=source_bin_id, on_hand_qty__gte=item.requested_qty).order_by('-on_hand_qty').first()
                if not source_bal and source_bin_id:
                    source_bal = qs.filter(bin_id=source_bin_id).order_by('-on_hand_qty').first()
                if not source_bal:
                    source_bal = qs.filter(on_hand_qty__gte=item.requested_qty).order_by('-on_hand_qty').first()
                if not source_bal:
                    source_bal = qs.order_by('-on_hand_qty').first()

                if source_bal:
                    source_bal.on_hand_qty -= item.requested_qty
                    source_bal.last_movement_at = timezone.now()
                    source_bal.save(update_fields=['on_hand_qty', 'last_movement_at', 'updated_at'])
                    source_bin_id = source_bal.bin_id
                    batch_no = item.batch_number or source_bal.batch_number

                StockMovement.objects.create(
                    transaction_number=f"TXN-TRF-OUT-{str(int(time.time() * 1000))[-6:]}-{random.randint(100, 999)}",
                    product=item.product,
                    source_warehouse=transfer.source_warehouse,
                    source_bin_id=source_bin_id,
                    dest_warehouse=transfer.dest_warehouse,
                    quantity=item.requested_qty,
                    uom=item.product.uom,
                    transaction_type='TRANSFER_OUT',
                    reference_type='STOCK_TRANSFER',
                    reference_id=transfer.transfer_number,
                    batch_number=batch_no or None,
                    performed_by=request.user,
                    notes=f'Dispatched in transfer {transfer.transfer_number}',
                )

                item.dispatched_qty = item.requested_qty
                item.status = 'DISPATCHED'
                item.source_bin_id = source_bin_id
                item.batch_number = batch_no or None
                item.save()

            transfer.status = 'IN_TRANSIT'
            transfer.save(update_fields=['status', 'updated_at'])

        log_audit(
            actor_id=str(request.user.id),
            action='DISPATCH',
            entity='StockTransfer',
            entity_id=str(transfer.id),
            reference=transfer.transfer_number,
        )
        return success_response(
            message='Stock dispatched and in transit to destination warehouse',
            data=_serialize_transfer(transfer),
        )


class ReceiveTransferView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN', 'WAREHOUSE_MANAGER', 'WAREHOUSE_STAFF')]

    def post(self, request, pk):
        transfer = StockTransfer.objects.prefetch_related('items__product__uom').filter(id=pk).first()
        if not transfer:
            return error_response('Transfer not found', status.HTTP_404_NOT_FOUND)
        if transfer.status != 'IN_TRANSIT':
            return error_response(f'Cannot receive transfer in status {transfer.status}')

        recv_items = request.data.get('items') or []
        if not recv_items:
            return error_response('items are required')

        with transaction.atomic():
            has_discrepancy = False
            items_by_id = {str(i.id): i for i in transfer.items.all()}

            for item_recv in recv_items:
                item = items_by_id.get(str(item_recv['itemId']))
                if not item:
                    continue
                recv_qty = float(item_recv['receivedQty'])
                dest_bin_id = item_recv['destBinId']
                discrepancy_qty = item.dispatched_qty - recv_qty
                if discrepancy_qty != 0:
                    has_discrepancy = True

                item.received_qty = recv_qty
                item.discrepancy_qty = discrepancy_qty
                item.dest_bin_id = dest_bin_id
                item.status = 'RECEIVED' if discrepancy_qty == 0 else 'DISCREPANCY'
                item.save()

                if recv_qty > 0:
                    StockMovement.objects.create(
                        transaction_number=f"TXN-TRF-IN-{str(int(time.time() * 1000))[-6:]}-{random.randint(100, 999)}",
                        product=item.product,
                        source_warehouse=transfer.source_warehouse,
                        dest_warehouse=transfer.dest_warehouse,
                        dest_bin_id=dest_bin_id,
                        quantity=recv_qty,
                        uom=item.product.uom,
                        transaction_type='TRANSFER_IN',
                        reference_type='STOCK_TRANSFER',
                        reference_id=transfer.transfer_number,
                        batch_number=item.batch_number,
                        performed_by=request.user,
                        notes=f"Destination received for {transfer.transfer_number}"
                        + (f" (Shortage: {discrepancy_qty})" if discrepancy_qty > 0 else ""),
                    )

                    target_batch = item.batch_number or ''
                    dest_bal = (
                        StockBalance.objects.select_for_update()
                        .filter(
                            product=item.product,
                            warehouse=transfer.dest_warehouse,
                            bin_id=dest_bin_id,
                            batch_number=target_batch,
                        )
                        .first()
                    )
                    if dest_bal:
                        dest_bal.on_hand_qty += recv_qty
                        dest_bal.last_movement_at = timezone.now()
                        dest_bal.save(update_fields=['on_hand_qty', 'last_movement_at', 'updated_at'])
                    else:
                        StockBalance.objects.create(
                            product=item.product,
                            warehouse=transfer.dest_warehouse,
                            bin_id=dest_bin_id,
                            batch_number=target_batch,
                            on_hand_qty=recv_qty,
                        )

            TransferReceipt.objects.create(
                stock_transfer=transfer,
                received_by=request.user,
                notes=request.data.get('notes'),
                has_discrepancy=has_discrepancy,
            )
            transfer.status = 'PARTIALLY_RECEIVED' if has_discrepancy else 'RECEIVED'
            transfer.save(update_fields=['status', 'updated_at'])

        serialized = _serialize_transfer(transfer)
        log_audit(
            actor_id=str(request.user.id),
            action='RECEIVE',
            entity='StockTransfer',
            entity_id=str(transfer.id),
            reference=transfer.transfer_number,
            after_value=serialized,
        )
        return success_response(
            message='Destination goods received, balances updated, and discrepancy logged',
            data=serialized,
        )
