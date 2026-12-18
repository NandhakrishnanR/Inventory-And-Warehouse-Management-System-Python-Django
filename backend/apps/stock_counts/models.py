import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone


class StockCount(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    count_number = models.CharField(max_length=60, unique=True)
    warehouse = models.ForeignKey('warehouse.Warehouse', on_delete=models.PROTECT, related_name='stock_counts')
    zone = models.ForeignKey('warehouse.WarehouseZone', on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_counts')
    count_type = models.CharField(max_length=30, default='CYCLE')
    status = models.CharField(max_length=30, default='DRAFT')
    planned_date = models.DateTimeField(null=True, blank=True)
    conducted_date = models.DateTimeField(null=True, blank=True)
    conducted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_counts_conducted')
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_counts_approved')
    notes = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'stock_counts'
        ordering = ['-created_at']


class StockCountItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    stock_count = models.ForeignKey(StockCount, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey('products.Product', on_delete=models.PROTECT, related_name='stock_count_items')
    bin = models.ForeignKey('warehouse.WarehouseBin', on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_counts')
    system_qty = models.FloatField(default=0.0)
    counted_qty = models.FloatField(default=0.0)
    variance_qty = models.FloatField(default=0.0)
    reason_code = models.CharField(max_length=40, null=True, blank=True)
    notes = models.TextField(null=True, blank=True)

    class Meta:
        db_table = 'stock_count_items'


class StockAdjustment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    adjustment_number = models.CharField(max_length=60, unique=True)
    stock_count = models.ForeignKey(StockCount, on_delete=models.SET_NULL, null=True, blank=True, related_name='adjustments')
    warehouse = models.ForeignKey('warehouse.Warehouse', on_delete=models.PROTECT, related_name='stock_adjustments')
    status = models.CharField(max_length=30, default='PENDING')
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='stock_adjustments_req')
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_adjustments_app')
    adjustment_date = models.DateTimeField(default=timezone.now)
    total_variance_cost = models.FloatField(default=0.0)
    reason = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'stock_adjustments'
