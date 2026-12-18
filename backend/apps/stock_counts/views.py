import random
import time
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from config.responses import error_response, success_response
from apps.accounts.permissions import require_roles
from apps.inventory.models import StockBalance, StockMovement
from apps.reports.tasks import log_audit
from apps.stock_counts.models import StockAdjustment, StockCount, StockCountItem


def _serialize_count(cnt):
    return {
        'id': str(cnt.id),
        'countNumber': cnt.count_number,
        'warehouseId': str(cnt.warehouse_id),
        'zoneId': str(cnt.zone_id) if cnt.zone_id else None,
        'countType': cnt.count_type,
        'status': cnt.status,
        'plannedDate': cnt.planned_date.isoformat() if cnt.planned_date else None,
        'conductedDate': cnt.conducted_date.isoformat() if cnt.conducted_date else None,
        'notes': cnt.notes,
        'createdAt': cnt.created_at.isoformat(),
        'warehouse': {'id': str(cnt.warehouse.id), 'code': cnt.warehouse.code, 'name': cnt.warehouse.name},
        'zone': {'id': str(cnt.zone.id), 'name': cnt.zone.name} if cnt.zone else None,
        'conductedBy': {'id': str(cnt.conducted_by.id), 'username': cnt.conducted_by.username} if cnt.conducted_by else None,
        'approvedBy': {'id': str(cnt.approved_by.id), 'username': cnt.approved_by.username} if cnt.approved_by else None,
        'items': [
            {
                'id': str(i.id),
                'productId': str(i.product_id),
                'binId': str(i.bin_id) if i.bin_id else None,
                'systemQty': i.system_qty,
                'countedQty': i.counted_qty,
                'varianceQty': i.variance_qty,
                'reasonCode': i.reason_code,
                'notes': i.notes,
                'product': {'id': str(i.product.id), 'sku': i.product.sku, 'name': i.product.name},
                'bin': {'id': str(i.bin.id), 'code': i.bin.code, 'name': i.bin.name} if i.bin else None,
            }
            for i in cnt.items.select_related('product', 'bin').all()
        ],
    }


class StockCountListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), require_roles('ADMIN', 'INVENTORY_MANAGER', 'WAREHOUSE_MANAGER')()]
        return [IsAuthenticated()]

    def get(self, request):
        counts = StockCount.objects.select_related('warehouse', 'zone', 'conducted_by', 'approved_by').prefetch_related(
            'items__product', 'items__bin'
        ).order_by('-created_at')
        return success_response(data=[_serialize_count(c) for c in counts])

    @transaction.atomic
    def post(self, request):
        wh_id = request.data.get('warehouseId')
        zone_id = request.data.get('zoneId') or None
        if not wh_id:
            return error_response('warehouseId is required')

        balances_qs = StockBalance.objects.select_related('product').filter(warehouse_id=wh_id)
        if zone_id:
            balances_qs = balances_qs.filter(bin__rack__zone_id=zone_id)

        count = StockCount.objects.create(
            count_number=f"CNT-{str(int(time.time() * 1000))[-6:]}",
            warehouse_id=wh_id,
            zone_id=zone_id,
            count_type=request.data.get('countType') or 'CYCLE',
            status='IN_PROGRESS',
            planned_date=timezone.now(),
            conducted_by=request.user,
            notes=request.data.get('notes'),
        )
        for b in balances_qs:
            StockCountItem.objects.create(
                stock_count=count,
                product=b.product,
                bin=b.bin,
                system_qty=b.on_hand_qty,
                counted_qty=b.on_hand_qty,
                variance_qty=0.0,
            )

        serialized = _serialize_count(count)
        log_audit(
            actor_id=str(request.user.id),
            action='CREATE',
            entity='StockCount',
            entity_id=str(count.id),
            reference=count.count_number,
            after_value=serialized,
        )
        return success_response(data=serialized, status_code=status.HTTP_201_CREATED)


class RecordCountQuantitiesView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN', 'WAREHOUSE_MANAGER', 'WAREHOUSE_STAFF')]

    def post(self, request, pk):
        count = StockCount.objects.prefetch_related('items').filter(id=pk).first()
        if not count:
            return error_response('Stock count not found', status.HTTP_404_NOT_FOUND)

        items_input = request.data.get('items') or []
        with transaction.atomic():
            items_map = {str(i.id): i for i in count.items.all()}
            for item_in in items_input:
                item = items_map.get(str(item_in['itemId']))
                if not item:
                    continue
                counted_qty = float(item_in['countedQty'])
                variance = counted_qty - item.system_qty
                item.counted_qty = counted_qty
                item.variance_qty = variance
                item.reason_code = item_in.get('reasonCode') or ('SURPLUS' if variance > 0 else ('LOSS' if variance < 0 else None))
                item.notes = item_in.get('notes')
                item.save()

            count.status = 'COMPLETED'
            count.conducted_date = timezone.now()
            count.save(update_fields=['status', 'conducted_date', 'updated_at'])

        return success_response(message='Stock counts recorded', data=_serialize_count(count))


class PostCountAdjustmentsView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN', 'INVENTORY_MANAGER')]

    def post(self, request, pk):
        count = StockCount.objects.prefetch_related('items__product__uom').filter(id=pk).first()
        if not count:
            return error_response('Stock count not found', status.HTTP_404_NOT_FOUND)
        if count.status != 'COMPLETED':
            return error_response('Stock count must be completed before posting adjustments')

        with transaction.atomic():
            adj_number = f"ADJ-{str(int(time.time() * 1000))[-6:]}"
            for item in count.items.all():
                if item.variance_qty == 0:
                    continue
                is_up = item.variance_qty > 0
                abs_qty = abs(item.variance_qty)

                StockMovement.objects.create(
                    transaction_number=f"TXN-ADJ-{str(int(time.time() * 1000))[-6:]}-{random.randint(100, 999)}",
                    product=item.product,
                    source_warehouse=None if is_up else count.warehouse,
                    source_bin=None if is_up else item.bin,
                    dest_warehouse=count.warehouse if is_up else None,
                    dest_bin=item.bin if is_up else None,
                    quantity=abs_qty,
                    uom=item.product.uom,
                    transaction_type='ADJUSTMENT_UP' if is_up else 'ADJUSTMENT_DOWN',
                    reference_type='STOCK_COUNT',
                    reference_id=count.count_number,
                    performed_by=request.user,
                    notes=f"Stock count adjustment ({item.reason_code or 'VARIANCE'}): System {item.system_qty} vs Counted {item.counted_qty}",
                )

                bal = (
                    StockBalance.objects.select_for_update()
                    .filter(product=item.product, warehouse=count.warehouse, bin=item.bin, batch_number='')
                    .first()
                )
                if not bal:
                    bal = (
                        StockBalance.objects.select_for_update()
                        .filter(product=item.product, warehouse=count.warehouse, bin=item.bin)
                        .order_by('-on_hand_qty')
                        .first()
                    )
                if bal:
                    bal.on_hand_qty = item.counted_qty
                    bal.last_movement_at = timezone.now()
                    bal.save(update_fields=['on_hand_qty', 'last_movement_at', 'updated_at'])
                else:
                    StockBalance.objects.create(
                        product=item.product, warehouse=count.warehouse, bin=item.bin, batch_number='', on_hand_qty=item.counted_qty
                    )

            StockAdjustment.objects.create(
                adjustment_number=adj_number,
                stock_count=count,
                warehouse=count.warehouse,
                status='POSTED',
                requested_by=request.user,
                approved_by=request.user,
                reason=f'Variance reconciliation for {count.count_number}',
            )
            count.status = 'APPROVED'
            count.approved_by = request.user
            count.save(update_fields=['status', 'approved_by', 'updated_at'])

        log_audit(
            actor_id=str(request.user.id),
            action='POST_LEDGER',
            entity='StockAdjustment',
            entity_id=str(count.id),
            reference=count.count_number,
        )
        return success_response(
            message='Adjustments successfully posted to stock ledger and balances reconciled',
            data=_serialize_count(count),
        )
