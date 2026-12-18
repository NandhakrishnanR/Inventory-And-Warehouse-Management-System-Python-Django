from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from config.responses import success_response
from apps.approvals.models import ApprovalInstance
from apps.inventory.models import StockBalance
from apps.products.models import Product
from apps.receiving.models import GoodsReceipt
from apps.reports.models import AuditLog, Notification
from apps.reports.tasks import check_low_stock_alerts
from apps.transfers.models import StockTransfer


class StockSummaryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        balances = StockBalance.objects.select_related('product__category', 'warehouse__site__city').all()
        products = Product.objects.prefetch_related('stock_balances').filter(product_status='ACTIVE')

        total_products = products.count()
        low_stock_products = 0
        out_of_stock_products = 0
        for p in products:
            total_qty = sum(b.on_hand_qty for b in p.stock_balances.all())
            if total_qty <= p.reorder_level:
                low_stock_products += 1
            if total_qty == 0:
                out_of_stock_products += 1

        total_stock_qty = 0.0
        total_stock_val = 0.0
        by_city = {}
        by_warehouse = {}
        by_category = {}

        for b in balances:
            total_stock_qty += b.on_hand_qty
            total_stock_val += b.on_hand_qty * (b.product.cost_price or 0.0)
            city_name = b.warehouse.site.city.name
            by_city[city_name] = by_city.get(city_name, 0.0) + b.on_hand_qty
            wh_name = b.warehouse.name
            by_warehouse[wh_name] = by_warehouse.get(wh_name, 0.0) + b.on_hand_qty
            cat_name = b.product.category.name if b.product.category else 'Uncategorized'
            by_category[cat_name] = by_category.get(cat_name, 0.0) + b.on_hand_qty

        return success_response(
            data={
                'metrics': {
                    'totalProducts': total_products,
                    'totalStockQuantity': total_stock_qty,
                    'totalStockValuation': round(total_stock_val, 2),
                    'lowStockProducts': low_stock_products,
                    'outOfStockProducts': out_of_stock_products,
                    'pendingApprovals': ApprovalInstance.objects.filter(status='PENDING').count(),
                    'pendingReceipts': GoodsReceipt.objects.filter(status='PUTAWAY_PENDING').count(),
                    'transfersInTransit': StockTransfer.objects.filter(status='IN_TRANSIT').count(),
                },
                'breakdowns': {
                    'byCity': by_city,
                    'byWarehouse': by_warehouse,
                    'byCategory': by_category,
                },
            }
        )


class ValuationReportView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        products = Product.objects.select_related('category', 'uom').prefetch_related('stock_balances').all()
        report = []
        for p in products:
            total_qty = sum(b.on_hand_qty for b in p.stock_balances.all())
            valuation = total_qty * p.cost_price
            report.append({
                'id': str(p.id),
                'sku': p.sku,
                'name': p.name,
                'category': p.category.name,
                'uom': p.uom.symbol,
                'costPrice': p.cost_price,
                'sellingPrice': p.selling_price,
                'totalQty': total_qty,
                'valuation': round(valuation, 2),
            })
        return success_response(data=report)


class AuditLogListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = AuditLog.objects.select_related('actor').order_by('-timestamp')
        entity = request.query_params.get('entity')
        action = request.query_params.get('action')
        limit = int(request.query_params.get('limit', 100))

        if entity:
            qs = qs.filter(entity=entity)
        if action:
            qs = qs.filter(action=action)

        data = [
            {
                'id': str(l.id),
                'action': l.action,
                'entity': l.entity,
                'entityId': l.entity_id,
                'reference': l.reference,
                'beforeValue': l.before_value,
                'afterValue': l.after_value,
                'ipAddress': l.ip_address,
                'userAgent': l.user_agent,
                'timestamp': l.timestamp.isoformat(),
                'actor': {'id': str(l.actor.id), 'username': l.actor.username, 'email': l.actor.email} if l.actor else None,
            }
            for l in qs[:limit]
        ]
        return success_response(data=data)


class NotificationListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        notifs = Notification.objects.filter(user=request.user).order_by('-created_at')[:30]
        data = [
            {
                'id': str(n.id),
                'title': n.title,
                'message': n.message,
                'type': n.type,
                'link': n.link,
                'isRead': n.is_read,
                'createdAt': n.created_at.isoformat(),
            }
            for n in notifs
        ]
        return success_response(data=data)


class MarkNotificationReadView(APIView):
    permission_classes = [IsAuthenticated]

    def put(self, request, pk):
        Notification.objects.filter(id=pk, user=request.user).update(is_read=True)
        return success_response(message='Notification marked as read')


class TriggerLowStockScanView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        task = check_low_stock_alerts.delay()
        return success_response(
            message='Celery low-stock scan queued',
            data={'taskId': str(task.id)},
        )
