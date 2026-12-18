import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone


class StockTransfer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    transfer_number = models.CharField(max_length=60, unique=True)
    source_warehouse = models.ForeignKey('warehouse.Warehouse', on_delete=models.PROTECT, related_name='transfers_as_source')
    dest_warehouse = models.ForeignKey('warehouse.Warehouse', on_delete=models.PROTECT, related_name='transfers_as_dest')
    status = models.CharField(max_length=30, default='DRAFT')
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='stock_transfers_req')
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_transfers_app')
    reason = models.TextField(null=True, blank=True)
    notes = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'stock_transfers'
        ordering = ['-created_at']


class StockTransferItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    stock_transfer = models.ForeignKey(StockTransfer, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey('products.Product', on_delete=models.PROTECT, related_name='transfer_items')
    source_bin = models.ForeignKey('warehouse.WarehouseBin', on_delete=models.SET_NULL, null=True, blank=True, related_name='transfers_as_source')
    dest_bin = models.ForeignKey('warehouse.WarehouseBin', on_delete=models.SET_NULL, null=True, blank=True, related_name='transfers_as_dest')
    requested_qty = models.FloatField()
    dispatched_qty = models.FloatField(default=0.0)
    received_qty = models.FloatField(default=0.0)
    discrepancy_qty = models.FloatField(default=0.0)
    status = models.CharField(max_length=30, default='PENDING')
    batch_number = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        db_table = 'stock_transfer_items'


class TransferDispatch(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    stock_transfer = models.ForeignKey(StockTransfer, on_delete=models.CASCADE, related_name='dispatches')
    dispatched_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='stock_dispatches')
    dispatch_date = models.DateTimeField(default=timezone.now)
    tracking_number = models.CharField(max_length=120, null=True, blank=True)
    carrier = models.CharField(max_length=120, null=True, blank=True)
    notes = models.TextField(null=True, blank=True)

    class Meta:
        db_table = 'transfer_dispatches'


class TransferReceipt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    stock_transfer = models.ForeignKey(StockTransfer, on_delete=models.CASCADE, related_name='receipts')
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='stock_transfer_receipts')
    receipt_date = models.DateTimeField(default=timezone.now)
    notes = models.TextField(null=True, blank=True)
    has_discrepancy = models.BooleanField(default=False)

    class Meta:
        db_table = 'transfer_receipts'
