import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone


class StockBalance(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey('products.Product', on_delete=models.CASCADE, related_name='stock_balances')
    warehouse = models.ForeignKey('warehouse.Warehouse', on_delete=models.CASCADE, related_name='stock_balances')
    bin = models.ForeignKey('warehouse.WarehouseBin', on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_balances')
    batch_number = models.CharField(max_length=100, null=True, blank=True, default='')
    on_hand_qty = models.FloatField(default=0.0)
    reserved_qty = models.FloatField(default=0.0)
    damaged_qty = models.FloatField(default=0.0)
    quarantined_qty = models.FloatField(default=0.0)
    in_transit_qty = models.FloatField(default=0.0)
    last_movement_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'stock_balances'
        unique_together = ('product', 'warehouse', 'bin', 'batch_number')
        indexes = [models.Index(fields=['product', 'warehouse'])]


class StockMovement(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    transaction_number = models.CharField(max_length=80, unique=True)
    product = models.ForeignKey('products.Product', on_delete=models.PROTECT, related_name='stock_movements')
    source_warehouse = models.ForeignKey('warehouse.Warehouse', on_delete=models.SET_NULL, null=True, blank=True, related_name='movements_as_source')
    source_bin = models.ForeignKey('warehouse.WarehouseBin', on_delete=models.SET_NULL, null=True, blank=True, related_name='movements_as_source')
    dest_warehouse = models.ForeignKey('warehouse.Warehouse', on_delete=models.SET_NULL, null=True, blank=True, related_name='movements_as_dest')
    dest_bin = models.ForeignKey('warehouse.WarehouseBin', on_delete=models.SET_NULL, null=True, blank=True, related_name='movements_as_dest')
    quantity = models.FloatField()
    uom = models.ForeignKey('products.UnitOfMeasure', on_delete=models.PROTECT, related_name='stock_movements')
    transaction_type = models.CharField(max_length=40)
    reference_type = models.CharField(max_length=40)
    reference_id = models.CharField(max_length=120, null=True, blank=True)
    batch_number = models.CharField(max_length=100, null=True, blank=True)
    serial_number = models.CharField(max_length=100, null=True, blank=True)
    performed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='stock_movements')
    notes = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'stock_movements'
        indexes = [
            models.Index(fields=['product', 'created_at']),
            models.Index(fields=['transaction_type', 'reference_type']),
        ]
        ordering = ['-created_at']


class StockReservation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey('products.Product', on_delete=models.CASCADE, related_name='stock_reservations')
    warehouse_id = models.UUIDField()
    bin_id = models.UUIDField(null=True, blank=True)
    quantity = models.FloatField()
    reservation_type = models.CharField(max_length=40)
    reference_id = models.CharField(max_length=120, null=True, blank=True)
    status = models.CharField(max_length=30, default='ACTIVE')
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'stock_reservations'


class StockLot(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey('products.Product', on_delete=models.CASCADE, related_name='stock_lots')
    lot_number = models.CharField(max_length=100, unique=True)
    manufacturing_date = models.DateTimeField(null=True, blank=True)
    expiry_date = models.DateTimeField(null=True, blank=True)
    supplier = models.ForeignKey('procurement.Supplier', on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_lots')
    initial_qty = models.FloatField()
    current_qty = models.FloatField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'stock_lots'


class SerialNumber(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey('products.Product', on_delete=models.CASCADE, related_name='serial_numbers')
    serial_number = models.CharField(max_length=120, unique=True)
    current_warehouse_id = models.UUIDField(null=True, blank=True)
    current_bin_id = models.UUIDField(null=True, blank=True)
    status = models.CharField(max_length=30, default='IN_STOCK')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'serial_numbers'


class MaterialRequest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request_number = models.CharField(max_length=60, unique=True)
    department = models.ForeignKey('accounts.Department', on_delete=models.PROTECT, related_name='material_requests')
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='material_requests_req')
    status = models.CharField(max_length=30, default='DRAFT')
    purpose = models.TextField(null=True, blank=True)
    required_date = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'material_requests'


class MaterialRequestItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request = models.ForeignKey(MaterialRequest, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey('products.Product', on_delete=models.PROTECT, related_name='material_req_items')
    requested_qty = models.FloatField()
    approved_qty = models.FloatField(default=0.0)
    issued_qty = models.FloatField(default=0.0)

    class Meta:
        db_table = 'material_request_items'


class StockIssue(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    issue_number = models.CharField(max_length=60, unique=True)
    material_request = models.ForeignKey(MaterialRequest, on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_issues')
    department = models.ForeignKey('accounts.Department', on_delete=models.PROTECT, related_name='stock_issues')
    warehouse = models.ForeignKey('warehouse.Warehouse', on_delete=models.PROTECT, related_name='stock_issues')
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='stock_issues_done')
    status = models.CharField(max_length=30, default='COMPLETED')
    issued_date = models.DateTimeField(default=timezone.now)
    notes = models.TextField(null=True, blank=True)

    class Meta:
        db_table = 'stock_issues'
        ordering = ['-issued_date']


class StockIssueItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    stock_issue = models.ForeignKey(StockIssue, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey('products.Product', on_delete=models.PROTECT, related_name='stock_issue_items')
    bin = models.ForeignKey('warehouse.WarehouseBin', on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_issue_items')
    quantity = models.FloatField()
    batch_number = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        db_table = 'stock_issue_items'


class StockReturn(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    return_number = models.CharField(max_length=60, unique=True)
    stock_issue = models.ForeignKey(StockIssue, on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_returns')
    returned_by_id = models.UUIDField()
    warehouse_id = models.UUIDField()
    return_date = models.DateTimeField(default=timezone.now)
    reason = models.TextField(null=True, blank=True)
    status = models.CharField(max_length=30, default='PENDING')

    class Meta:
        db_table = 'stock_returns'
