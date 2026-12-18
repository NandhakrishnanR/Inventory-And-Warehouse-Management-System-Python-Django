from django.contrib import admin
from .models import (
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseRequisition,
    PurchaseRequisitionItem,
    Quotation,
    QuotationItem,
    Supplier,
    SupplierContact,
)


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'contact_person', 'email', 'payment_terms', 'is_active')
    search_fields = ('code', 'name')


@admin.register(PurchaseRequisition)
class PurchaseRequisitionAdmin(admin.ModelAdmin):
    list_display = ('pr_number', 'department', 'requested_by', 'status', 'total_estimated_cost', 'created_at')
    list_filter = ('status', 'department')
    search_fields = ('pr_number',)


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    list_display = ('po_number', 'supplier', 'requisition', 'status', 'total_amount', 'order_date')
    list_filter = ('status', 'supplier')
    search_fields = ('po_number',)


admin.site.register(SupplierContact)
admin.site.register(PurchaseRequisitionItem)
admin.site.register(Quotation)
admin.site.register(QuotationItem)
admin.site.register(PurchaseOrderItem)
