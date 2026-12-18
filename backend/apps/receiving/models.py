import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone


class GoodsReceipt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    grn_number = models.CharField(max_length=60, unique=True)
    purchase_order = models.ForeignKey('procurement.PurchaseOrder', on_delete=models.SET_NULL, null=True, blank=True, related_name='goods_receipts')
    supplier = models.ForeignKey('procurement.Supplier', on_delete=models.PROTECT, related_name='goods_receipts')
    warehouse = models.ForeignKey('warehouse.Warehouse', on_delete=models.PROTECT, related_name='goods_receipts')
    receipt_date = models.DateTimeField(default=timezone.now)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='goods_receipts')
    status = models.CharField(max_length=40, default='DRAFT')
    remarks = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'goods_receipts'
        ordering = ['-created_at']


class GoodsReceiptItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    goods_receipt = models.ForeignKey(GoodsReceipt, on_delete=models.CASCADE, related_name='items')
    po_item = models.ForeignKey('procurement.PurchaseOrderItem', on_delete=models.SET_NULL, null=True, blank=True, related_name='grn_items')
    product = models.ForeignKey('products.Product', on_delete=models.PROTECT, related_name='grn_items')
    delivered_qty = models.FloatField()
    accepted_qty = models.FloatField()
    damaged_qty = models.FloatField(default=0.0)
    rejected_qty = models.FloatField(default=0.0)
    pending_inspection_qty = models.FloatField(default=0.0)
    batch_number = models.CharField(max_length=100, null=True, blank=True)
    expiry_date = models.DateTimeField(null=True, blank=True)
    remarks = models.TextField(null=True, blank=True)

    class Meta:
        db_table = 'goods_receipt_items'


class PutawayTask(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    goods_receipt_item = models.ForeignKey(GoodsReceiptItem, on_delete=models.CASCADE, related_name='putaway_tasks')
    product = models.ForeignKey('products.Product', on_delete=models.PROTECT, related_name='putaway_tasks')
    quantity = models.FloatField()
    target_bin = models.ForeignKey('warehouse.WarehouseBin', on_delete=models.PROTECT, related_name='putaway_tasks')
    status = models.CharField(max_length=30, default='PENDING')
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_putaways')
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'putaway_tasks'
        ordering = ['-created_at']
