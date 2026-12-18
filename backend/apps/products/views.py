from django.db import IntegrityError
from django.db.models import Q
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from config.responses import error_response, success_response
from apps.accounts.permissions import require_roles
from apps.products.models import Product, ProductCategory, UnitOfMeasure
from apps.reports.tasks import log_audit


def _serialize_product(p, include_details=False):
    balances = list(p.stock_balances.select_related('warehouse', 'bin').all())
    total_on_hand = sum(b.on_hand_qty for b in balances)
    total_reserved = sum(b.reserved_qty for b in balances)
    total_available = max(0.0, total_on_hand - total_reserved)

    data = {
        'id': str(p.id),
        'sku': p.sku,
        'barcode': p.barcode,
        'name': p.name,
        'description': p.description,
        'categoryId': str(p.category_id),
        'uomId': str(p.uom_id),
        'category': {'id': str(p.category.id), 'code': p.category.code, 'name': p.category.name},
        'uom': {'id': str(p.uom.id), 'code': p.uom.code, 'name': p.uom.name, 'symbol': p.uom.symbol},
        'brand': p.brand,
        'productStatus': p.product_status,
        'minStock': p.min_stock,
        'maxStock': p.max_stock,
        'reorderLevel': p.reorder_level,
        'isBatchTracked': p.is_batch_tracked,
        'isSerialTracked': p.is_serial_tracked,
        'costPrice': p.cost_price,
        'sellingPrice': p.selling_price,
        'totalOnHand': total_on_hand,
        'totalReserved': total_reserved,
        'totalAvailable': total_available,
        'isLowStock': total_on_hand <= p.reorder_level,
        'isOutOfStock': total_on_hand == 0,
        'stockBalances': [
            {
                'id': str(b.id),
                'onHandQty': b.on_hand_qty,
                'reservedQty': b.reserved_qty,
                'warehouse': {'id': str(b.warehouse.id), 'code': b.warehouse.code, 'name': b.warehouse.name},
                'bin': {'id': str(b.bin.id), 'code': b.bin.code, 'name': b.bin.name} if b.bin else None,
            }
            for b in balances
        ],
    }
    return data


class ProductListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated(), require_roles('ADMIN', 'INVENTORY_MANAGER', 'PROCUREMENT_OFFICER')()]
        return [IsAuthenticated()]

    def get(self, request):
        qs = Product.objects.select_related('category', 'uom').prefetch_related('stock_balances__warehouse', 'stock_balances__bin')
        cat_id = request.query_params.get('categoryId')
        search = request.query_params.get('search')
        status_filter = request.query_params.get('status')
        low_stock_only = request.query_params.get('lowStockOnly')

        if cat_id:
            qs = qs.filter(category_id=cat_id)
        if status_filter:
            qs = qs.filter(product_status=status_filter)
        if search:
            qs = qs.filter(Q(sku__icontains=search) | Q(name__icontains=search) | Q(barcode__icontains=search))

        items = [_serialize_product(p) for p in qs.order_by('name')]
        if low_stock_only == 'true':
            items = [i for i in items if i['isLowStock']]
        return success_response(data=items)

    def post(self, request):
        try:
            product = Product.objects.create(
                sku=request.data['sku'].strip(),
                barcode=request.data.get('barcode') or None,
                name=request.data['name'].strip(),
                description=request.data.get('description'),
                category_id=request.data['categoryId'],
                uom_id=request.data['uomId'],
                brand=request.data.get('brand'),
                min_stock=float(request.data.get('minStock', 0)),
                max_stock=float(request.data.get('maxStock', 1000)),
                reorder_level=float(request.data.get('reorderLevel', 10)),
                is_batch_tracked=bool(request.data.get('isBatchTracked', False)),
                is_serial_tracked=bool(request.data.get('isSerialTracked', False)),
                cost_price=float(request.data.get('costPrice', 0)),
                selling_price=float(request.data.get('sellingPrice', 0)),
            )
        except IntegrityError:
            return error_response(f"Product with SKU '{request.data.get('sku')}' already exists", status.HTTP_409_CONFLICT)

        serialized = _serialize_product(product)
        log_audit(
            actor_id=str(request.user.id),
            action='CREATE',
            entity='Product',
            entity_id=str(product.id),
            reference=product.sku,
            after_value=serialized,
        )
        return success_response(data=serialized, status_code=status.HTTP_201_CREATED)


class ProductDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        product = Product.objects.select_related('category', 'uom').prefetch_related('stock_balances__warehouse', 'stock_balances__bin').filter(id=pk).first()
        if not product:
            return error_response('Product not found', status.HTTP_404_NOT_FOUND)
        return success_response(data=_serialize_product(product, include_details=True))


class ProductCategoryListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        cats = ProductCategory.objects.all().order_by('name')
        data = [
            {
                'id': str(c.id),
                'code': c.code,
                'name': c.name,
                'description': c.description,
                '_count': {'products': c.products.count()},
            }
            for c in cats
        ]
        return success_response(data=data)


class UnitOfMeasureListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        units = UnitOfMeasure.objects.all().order_by('name')
        data = [
            {
                'id': str(u.id),
                'code': u.code,
                'name': u.name,
                'symbol': u.symbol,
                'precision': u.precision,
                'conversionRate': u.conversion_rate,
            }
            for u in units
        ]
        return success_response(data=data)
