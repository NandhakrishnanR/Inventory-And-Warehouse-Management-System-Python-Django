from django.contrib import admin
from .models import StockAdjustment, StockCount, StockCountItem


@admin.register(StockCount)
class StockCountAdmin(admin.ModelAdmin):
    list_display = ('count_number', 'warehouse', 'count_type', 'status', 'conducted_by', 'created_at')
    list_filter = ('status', 'count_type')


admin.site.register(StockCountItem)
admin.site.register(StockAdjustment)
