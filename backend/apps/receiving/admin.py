from django.contrib import admin
from .models import GoodsReceipt, GoodsReceiptItem, PutawayTask


@admin.register(GoodsReceipt)
class GoodsReceiptAdmin(admin.ModelAdmin):
    list_display = ('grn_number', 'purchase_order', 'supplier', 'warehouse', 'status', 'receipt_date')
    list_filter = ('status', 'warehouse')
    search_fields = ('grn_number',)


@admin.register(PutawayTask)
class PutawayTaskAdmin(admin.ModelAdmin):
    list_display = ('product', 'quantity', 'target_bin', 'status', 'assigned_to', 'completed_at')
    list_filter = ('status',)


admin.site.register(GoodsReceiptItem)
