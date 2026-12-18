from django.contrib import admin
from .models import StockTransfer, StockTransferItem, TransferDispatch, TransferReceipt


@admin.register(StockTransfer)
class StockTransferAdmin(admin.ModelAdmin):
    list_display = ('transfer_number', 'source_warehouse', 'dest_warehouse', 'status', 'requested_by', 'created_at')
    list_filter = ('status',)
    search_fields = ('transfer_number',)


admin.site.register(StockTransferItem)
admin.site.register(TransferDispatch)
admin.site.register(TransferReceipt)
