from django.contrib import admin
from .models import (
    MaterialRequest,
    MaterialRequestItem,
    SerialNumber,
    StockBalance,
    StockIssue,
    StockIssueItem,
    StockLot,
    StockMovement,
    StockReservation,
    StockReturn,
)


@admin.register(StockBalance)
class StockBalanceAdmin(admin.ModelAdmin):
    list_display = ('product', 'warehouse', 'bin', 'batch_number', 'on_hand_qty', 'reserved_qty', 'last_movement_at')
    list_filter = ('warehouse',)
    search_fields = ('product__sku', 'product__name', 'bin__code')


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ('transaction_number', 'transaction_type', 'reference_type', 'reference_id', 'product', 'quantity', 'performed_by', 'created_at')
    list_filter = ('transaction_type', 'reference_type')
    search_fields = ('transaction_number', 'reference_id', 'product__sku')


admin.site.register(StockReservation)
admin.site.register(StockLot)
admin.site.register(SerialNumber)
admin.site.register(MaterialRequest)
admin.site.register(MaterialRequestItem)
admin.site.register(StockIssue)
admin.site.register(StockIssueItem)
admin.site.register(StockReturn)
