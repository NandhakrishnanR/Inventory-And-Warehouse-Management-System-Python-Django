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
from apps.inventory.models import StockBalance, StockIssue, StockIssueItem, StockMovement
from apps.products.models import Product
from apps.reports.tasks import log_audit
from apps.warehouse.models import WarehouseBin


class StockBalanceListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = StockBalance.objects.select_related(
            'product__uom', 'product__category', 'warehouse__site', 'bin__rack__zone'
        ).order_by('warehouse__code', 'product__name')

        wh_id = request.query_params.get('warehouseId')
        prod_id = request.query_params.get('productId')
        bin_id = request.query_params.get('binId')
        if wh_id:
            qs = qs.filter(warehouse_id=wh_id)
        if prod_id:
            qs = qs.filter(product_id=prod_id)
        if bin_id:
            qs = qs.filter(bin_id=bin_id)

        data = []
        for b in qs:
            available = max(0.0, b.on_hand_qty - b.reserved_qty - b.damaged_qty - b.quarantined_qty)
            data.append({
                'id': str(b.id),
                'productId': str(b.product_id),
                'warehouseId': str(b.warehouse_id),
                'binId': str(b.bin_id) if b.bin_id else None,
                'batchNumber': b.batch_number,
                'onHandQty': b.on_hand_qty,
                'reservedQty': b.reserved_qty,
                'damagedQty': b.damaged_qty,
                'quarantinedQty': b.quarantined_qty,
                'inTransitQty': b.in_transit_qty,
                'availableQty': available,
                'lastMovementAt': b.last_movement_at.isoformat(),
                'product': {
                    'id': str(b.product.id),
                    'sku': b.product.sku,
                    'name': b.product.name,
                    'costPrice': b.product.cost_price,
                    'reorderLevel': b.product.reorder_level,
                    'uom': {'id': str(b.product.uom.id), 'symbol': b.product.uom.symbol, 'name': b.product.uom.name},
                    'category': {'id': str(b.product.category.id), 'name': b.product.category.name},
                },
                'warehouse': {'id': str(b.warehouse.id), 'code': b.warehouse.code, 'name': b.warehouse.name},
                'bin': {
                    'id': str(b.bin.id),
                    'code': b.bin.code,
                    'name': b.bin.name,
                    'binType': b.bin.bin_type,
                } if b.bin else None,
            })
        return success_response(data=data)


class StockMovementListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = StockMovement.objects.select_related(
            'product__uom', 'source_warehouse', 'source_bin', 'dest_warehouse', 'dest_bin', 'performed_by'
        ).order_by('-created_at')

        prod_id = request.query_params.get('productId')
        wh_id = request.query_params.get('warehouseId')
        txn_type = request.query_params.get('transactionType')
        limit = int(request.query_params.get('limit', 50))
        page = int(request.query_params.get('page', 1))

        if prod_id:
            qs = qs.filter(product_id=prod_id)
        if txn_type:
            qs = qs.filter(transaction_type=txn_type)
        if wh_id:
            qs = qs.filter(Q(source_warehouse_id=wh_id) | Q(dest_warehouse_id=wh_id))

        total = qs.count()
        offset = max(0, (page - 1) * limit)
        rows = qs[offset : offset + limit]

        data = [
            {
                'id': str(m.id),
                'transactionNumber': m.transaction_number,
                'productId': str(m.product_id),
                'quantity': m.quantity,
                'transactionType': m.transaction_type,
                'referenceType': m.reference_type,
                'referenceId': m.reference_id,
                'batchNumber': m.batch_number,
                'notes': m.notes,
                'createdAt': m.created_at.isoformat(),
                'product': {'sku': m.product.sku, 'name': m.product.name, 'uom': {'symbol': m.product.uom.symbol}},
                'sourceWarehouse': {'name': m.source_warehouse.name, 'code': m.source_warehouse.code} if m.source_warehouse else None,
                'sourceBin': {'code': m.source_bin.code} if m.source_bin else None,
                'destWarehouse': {'name': m.dest_warehouse.name, 'code': m.dest_warehouse.code} if m.dest_warehouse else None,
                'destBin': {'code': m.dest_bin.code} if m.dest_bin else None,
                'performedBy': {'id': str(m.performed_by.id), 'username': m.performed_by.username},
            }
            for m in rows
        ]
        return success_response(
            data=data,
            pagination={
                'total': total,
                'page': page,
                'limit': limit,
                'totalPages': max(1, (total + limit - 1) // limit),
            },
        )


class DirectReceiptView(APIView):
    permission_classes = [IsAuthenticated, require_roles('ADMIN', 'INVENTORY_MANAGER', 'WAREHOUSE_MANAGER')]

    def post(self, request):
        wh_id = request.data.get('warehouseId')
        bin_id = request.data.get('binId')
        prod_id = request.data.get('productId')
        qty = float(request.data.get('quantity') or 0)
        if not wh_id or not bin_id or not prod_id or qty <= 0:
            return error_response('warehouseId, binId, productId, and positive quantity are required')

        product = Product.objects.select_related('uom').filter(id=prod_id).first()
        if not product:
            return error_response('Product not found', status.HTTP_404_NOT_FOUND)

        bin_obj = WarehouseBin.objects.filter(id=bin_id, is_active=True, warehouse_id=wh_id).first()
        if not bin_obj:
            return error_response('Invalid or inactive storage bin', status.HTTP_400_BAD_REQUEST)

        batch_val = request.data.get('batchNumber') or ''
        txn_number = f"TXN-REC-{str(int(time.time() * 1000))[-6:]}"

        with transaction.atomic():
            movement = StockMovement.objects.create(
                transaction_number=txn_number,
                product=product,
                dest_warehouse_id=wh_id,
                dest_bin=bin_obj,
                quantity=qty,
                uom=product.uom,
                transaction_type='RECEIPT',
                reference_type='MANUAL',
                reference_id=f"DIR-{str(int(time.time()))[-4:]}",
                batch_number=batch_val or None,
                serial_number=request.data.get('serialNumber') or None,
                performed_by=request.user,
                notes=request.data.get('notes') or 'Direct controlled inventory intake',
            )

            bal = (
                StockBalance.objects.select_for_update()
                .filter(product=product, warehouse_id=wh_id, bin=bin_obj, batch_number=batch_val)
                .first()
            )
            if bal:
                bal.on_hand_qty += qty
                bal.last_movement_at = timezone.now()
                bal.save(update_fields=['on_hand_qty', 'last_movement_at', 'updated_at'])
            else:
                bal = StockBalance.objects.create(
                    product=product, warehouse_id=wh_id, bin=bin_obj, batch_number=batch_val, on_hand_qty=qty
                )

        log_audit(
            actor_id=str(request.user.id),
            action='POST_LEDGER',
            entity='StockMovement',
            entity_id=str(movement.id),
            reference=movement.transaction_number,
            after_value={'product': product.sku, 'quantity': qty, 'warehouseId': wh_id, 'binId': bin_id},
        )
        return success_response(
            message='Receipt posted directly to ledger with consistent balance update',
            data={'transactionNumber': movement.transaction_number, 'balanceId': str(bal.id), 'onHandQty': bal.on_hand_qty},
            status_code=status.HTTP_201_CREATED,
        )


class StockIssueListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), require_roles('ADMIN', 'WAREHOUSE_MANAGER', 'WAREHOUSE_STAFF')()]
        return [IsAuthenticated()]

    def get(self, request):
        issues = StockIssue.objects.select_related('department', 'warehouse', 'issued_by').prefetch_related(
            'items__product', 'items__bin'
        ).order_by('-issued_date')
        data = [
            {
                'id': str(iss.id),
                'issueNumber': iss.issue_number,
                'status': iss.status,
                'issuedDate': iss.issued_date.isoformat(),
                'notes': iss.notes,
                'department': {'id': str(iss.department.id), 'name': iss.department.name},
                'warehouse': {'id': str(iss.warehouse.id), 'name': iss.warehouse.name},
                'issuedBy': {'id': str(iss.issued_by.id), 'username': iss.issued_by.username},
                'items': [
                    {
                        'id': str(i.id),
                        'quantity': i.quantity,
                        'product': {'sku': i.product.sku, 'name': i.product.name},
                        'bin': {'code': i.bin.code} if i.bin else None,
                    }
                    for i in iss.items.all()
                ],
            }
            for iss in issues
        ]
        return success_response(data=data)

    def post(self, request):
        dept_id = request.data.get('departmentId')
        wh_id = request.data.get('warehouseId')
        items = request.data.get('items') or []
        if not dept_id or not wh_id or not items:
            return error_response('departmentId, warehouseId, and items are required')

        issue_number = f"ISS-{str(int(time.time() * 1000))[-6:]}"

        try:
            with transaction.atomic():
                for item in items:
                    batch_val = item.get('batchNumber') or ''
                    bal = (
                        StockBalance.objects.select_for_update()
                        .filter(
                            product_id=item['productId'],
                            warehouse_id=wh_id,
                            bin_id=item['binId'],
                            batch_number=batch_val,
                        )
                        .first()
                    )
                    available = (
                        (bal.on_hand_qty - bal.reserved_qty - bal.damaged_qty - bal.quarantined_qty) if bal else 0.0
                    )
                    req_qty = float(item['quantity'])
                    if not bal or available < req_qty:
                        raise ValueError(
                            f'Insufficient available stock for item in selected bin. Available: {available}, Requested: {req_qty}'
                        )

                stock_issue = StockIssue.objects.create(
                    issue_number=issue_number,
                    material_request_id=request.data.get('materialRequestId') or None,
                    department_id=dept_id,
                    warehouse_id=wh_id,
                    issued_by=request.user,
                    status='COMPLETED',
                    notes=request.data.get('notes'),
                )

                for item in items:
                    req_qty = float(item['quantity'])
                    batch_val = item.get('batchNumber') or ''
                    product = Product.objects.get(id=item['productId'])

                    StockIssueItem.objects.create(
                        stock_issue=stock_issue,
                        product=product,
                        bin_id=item['binId'],
                        quantity=req_qty,
                        batch_number=batch_val or None,
                    )

                    StockMovement.objects.create(
                        transaction_number=f"TXN-ISS-{str(int(time.time() * 1000))[-6:]}-{random.randint(100, 999)}",
                        product=product,
                        source_warehouse_id=wh_id,
                        source_bin_id=item['binId'],
                        quantity=req_qty,
                        uom=product.uom,
                        transaction_type='ISSUE',
                        reference_type='MATERIAL_REQUEST',
                        reference_id=stock_issue.issue_number,
                        batch_number=batch_val or None,
                        performed_by=request.user,
                        notes=f'Departmental stock issue {stock_issue.issue_number}',
                    )

                    bal = StockBalance.objects.select_for_update().get(
                        product_id=item['productId'], warehouse_id=wh_id, bin_id=item['binId'], batch_number=batch_val
                    )
                    bal.on_hand_qty -= req_qty
                    bal.last_movement_at = timezone.now()
                    bal.save(update_fields=['on_hand_qty', 'last_movement_at', 'updated_at'])
        except ValueError as err:
            return error_response(str(err), status.HTTP_400_BAD_REQUEST)

        log_audit(
            actor_id=str(request.user.id),
            action='POST_LEDGER',
            entity='StockIssue',
            entity_id=str(stock_issue.id),
            reference=stock_issue.issue_number,
        )
        return success_response(
            message='Material issued successfully and recorded in stock ledger',
            data={'id': str(stock_issue.id), 'issueNumber': stock_issue.issue_number},
            status_code=status.HTTP_201_CREATED,
        )
